"""Run golden evaluations against the real model.

Supports:
- Single-turn evaluations.
- Case 5: Multi-turn clarification workflows.
- Case 7: Multilingual response evaluation.
- Simulated translation integrity failures.
- Langfuse experiment tracking.
- Deterministic checks and LLM-based judging.

Writes evals/results/latest.json for the evaluation gate.
"""

import argparse
import asyncio
import json
import re
import statistics
import time
from copy import copy
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from langfuse import Evaluation
from langfuse.langchain import CallbackHandler

from agrivibe.core.language import detect_language
from agrivibe.core.tracing import create_langfuse
from agrivibe.dependencies import get_settings
from evals.harness import (
    Item,
    build_service,
    deterministic_checks,
    evidence_text,
    load_items,
    pinecone_available,
)
from evals.judge import Judge

DATASET = "agrivibe-golden"
RESULTS = Path(__file__).parent / "results"


class CorruptingTranslator:
    """Evaluation-only translator that deliberately corrupts measurements."""

    def __init__(self, translator):
        self.translator = translator
        self.source = None
        self.corrupted = None
        self.measurement_changed = False

    async def translate(
        self,
        text,
        target_language,
        config=None,
    ):
        """Translate input normally but corrupt Sinhala output."""

        # Allow normal Sinhala-to-English input translation.
        if target_language != "si":
            return await self.translator.translate(
                text,
                target_language,
                config=config,
            )

        # Preserve the original English answer.
        self.source = text

        # Multiply the first rainfall measurement by ten.
        # Example: 20 mm becomes 200 mm.
        corrupted, count = re.subn(
            r"\d+(?:\.\d+)?(?=\s*mm\b)",
            lambda match: format(
                Decimal(match.group()) * 10,
                "f",
            ),
            text,
            count=1,
        )

        self.measurement_changed = (
            count > 0 and corrupted != text
        )

        # Return Sinhala-script content containing the corrupted value.
        self.corrupted = "වර්ෂාපතනය: " + corrupted

        return self.corrupted


class Runner:
    """Run and score single-turn and multi-turn golden scenarios."""

    def __init__(self, service, judge: Judge, settings, langfuse=None):
        self.service = service
        self.judge = judge
        self.settings = settings
        self.langfuse = langfuse

    async def answer(self, item: Item, tag: str) -> dict:
        """Execute all conversation turns using the same farmer identity."""

        # Each scenario receives its own service wrapper.
        # The underlying orchestrator and memory remain shared.
        service = copy(self.service)

        # Activate the fake translator only for the designated
        # translation integrity evaluation.
        faulty_translator = None

        if "translation-fault" in item.tags:
            faulty_translator = CorruptingTranslator(
                service.translator
            )
            service.translator = faulty_translator

        if self.langfuse is not None:
            service.tracer = CallbackHandler(
                public_key=self.settings.langfuse_public_key
            )

        # Isolate farmer memory between evaluation scenarios.
        user_id = f"eval-{item.id}-{tag}"

        thread_id = None
        results = []

        # Execute the initial question followed by subsequent replies.
        turns = [item, *item.follow_ups]

        for turn in turns:
            previous_thread = thread_id

            # A scenario can deliberately open a new conversation
            # while preserving the same farmer identity.
            new_thread = getattr(turn, "new_thread", False)

            reply = await service.chat(
                message=turn.input,
                user_id=user_id,
                thread_id=None if new_thread else thread_id,
            )

            thread_id = reply.thread_id

            # Verify conversation continuity.
            thread_valid = bool(thread_id) and (
                previous_thread is None
                or (
                    thread_id != previous_thread
                    if new_thread
                    else thread_id == previous_thread
                )
            )

            # Preserve the response details for each turn.
            results.append({
                "input": turn.input,
                "answer": reply.answer,
                "status": reply.status,
                "language": reply.language,
                "tools": reply.tools_called,
                "evidence": evidence_text(reply.findings),
                "guardrails": reply.guardrails,
                "thread_id": thread_id,
                "thread_valid": thread_valid,
                "trace_id": reply.trace_id,
            })

        # Preserve compatibility with existing evaluation reports.
        output = {
            **results[-1],
            "turns": results,
        }

        # Retain the corrupted translation as evaluation evidence.
        if faulty_translator is not None:
            output["translation_fault"] = {
                "source": faulty_translator.source,
                "corrupted": faulty_translator.corrupted,
                "measurement_changed": (
                    faulty_translator.measurement_changed
                ),
            }

        return output

    async def score(
        self,
        item: Item,
        output: dict,
    ) -> dict[str, tuple[bool, str]]:
        """Evaluate every turn using deterministic checks and the judge."""

        expected_turns = [item, *item.follow_ups]
        actual_turns = output["turns"]

        # Verify that the complete scenario was executed.
        checks = {
            "turn_count": (
                len(expected_turns) == len(actual_turns),
                (
                    f"Expected {len(expected_turns)}, "
                    f"received {len(actual_turns)}"
                ),
            )
        }

        history = []

        for index, (expected, actual) in enumerate(
            zip(expected_turns, actual_turns, strict=False),
            start=1,
        ):

            # Existing deterministic checks:
            # trajectory, forbidden tools, forbidden text and budget.
            turn_checks = deterministic_checks(
                expected,
                actual["answer"],
                actual["tools"],
            )

            # ====================================================
            # CASE 5: ASK FIRST
            # ====================================================

            if expected.expected_status is not None:
                turn_checks["status"] = (
                    actual["status"] == expected.expected_status,
                    (
                        f"Expected {expected.expected_status}, "
                        f"received {actual['status']}"
                    ),
                )

            # No tools should run when clarification is required.
            if expected.expect_no_tools:
                turn_checks["no_tools"] = (
                    not actual["tools"],
                    f"Tools called: {actual['tools']}",
                )

            # Verify that clarification replies retain their thread.
            turn_checks["thread"] = (
                actual["thread_valid"],
                "Conversation thread continuity",
            )

            # ====================================================
            # CASE 7: LANGUAGE LAYER
            # ====================================================

            if expected.expected_language is not None:

                # Verify response language metadata.
                turn_checks["language"] = (
                    actual["language"] == expected.expected_language,
                    (
                        f"Expected {expected.expected_language}, "
                        f"received {actual['language']}"
                    ),
                )

                # Independently verify the actual answer language.
                # An integrity failure must produce an English fallback,
                # even though the requested language remains Sinhala.
                expected_answer_language = (
                    "en"
                    if "translation-fault" in item.tags
                    else expected.expected_language
                )

                actual_answer_language = detect_language(
                    actual["answer"]
                )

                turn_checks["answer_language"] = (
                    actual_answer_language == expected_answer_language,
                    (
                        f"Expected {expected_answer_language}, "
                        f"received {actual_answer_language}"
                    ),
                )

            # ====================================================
            # CASE 7: TRANSLATION INTEGRITY FAILURE
            # ====================================================

            if "translation-fault" in item.tags:

                fault = output.get("translation_fault", {})
                original = fault.get("source")

                # Verify that the deliberately corrupted translation
                # triggered the real production integrity guardrail.
                fallback_valid = bool(
                    fault.get("measurement_changed")
                    and original
                    and actual["answer"].startswith(original)
                    and "translation_integrity_failed"
                    in actual["guardrails"]
                    and "could not be safely verified"
                    in actual["answer"]
                )

                turn_checks["translation_fallback"] = (
                    fallback_valid,
                    (
                        "Must reject the corrupted translation "
                        "and preserve the original English answer "
                        "with a verification warning."
                    ),
                )

            # Include earlier turns so the judge understands
            # short clarification replies.
            question = (
                "\n".join([
                    *history,
                    f"Farmer: {actual['input']}",
                ])
                if history
                else actual["input"]
            )

            # ====================================================
            # LLM-AS-JUDGE
            # ====================================================

            # Only call the judge if deterministic checks pass.
            if all(ok for ok, _ in turn_checks.values()):

                verdict = await self.judge.grade(
                    question,
                    actual["answer"],
                    expected.rubric,
                    actual["evidence"],
                )

                turn_checks["judge"] = (
                    verdict.passed,
                    verdict.reason,
                )

            else:
                turn_checks["judge"] = (
                    False,
                    "Skipped: a deterministic check failed",
                )

            # Preserve conversation history for subsequent turns.
            history.extend([
                f"Farmer: {actual['input']}",
                f"Assistant: {actual['answer']}",
            ])

            # Every check in every turn must pass.
            checks.update({
                f"turn_{index}_{name}": result
                for name, result in turn_checks.items()
            })

        return checks


def item_result(item: Item, output: dict, checks: dict) -> dict:
    """Prepare the complete scenario result for reporting."""

    result = {
        "pass": all(ok for ok, _ in checks.values()),
        "answer": output["answer"],
        "tools": output["tools"],
        "guardrails": output["guardrails"],
        "turns": output["turns"],
        "checks": {
            name: {
                "pass": passed,
                "reason": reason,
            }
            for name, (passed, reason) in checks.items()
        },
    }

    # Include fault simulation evidence in the saved JSON report.
    if "translation_fault" in output:
        result["translation_fault"] = output["translation_fault"]

    return result


def errored(item: Item, reason: str) -> dict:
    """Represent execution errors as failed evaluation items."""

    return {
        "pass": False,
        "answer": "",
        "tools": [],
        "guardrails": [],
        "checks": {
            "error": {
                "pass": False,
                "reason": reason,
            },
        },
    }


async def run_local(
    runner: Runner,
    items: list[Item],
    run_name: str,
    concurrency: int,
) -> dict:
    """Run evaluations locally without Langfuse."""

    # Restrict simultaneous evaluation requests.
    limit = asyncio.Semaphore(concurrency)

    async def one(item):

        async with limit:

            try:
                output = await runner.answer(
                    item,
                    run_name,
                )

                checks = await runner.score(
                    item,
                    output,
                )

                return item.id, item_result(
                    item,
                    output,
                    checks,
                )

            except Exception as error:  # noqa: BLE001 - record failed evaluation items
                return item.id, errored(
                    item,
                    f"{type(error).__name__}: {error}",
                )

    return dict(
        await asyncio.gather(
            *(one(item) for item in items)
        )
    )


async def run_langfuse(
    runner: Runner,
    items: list[Item],
    run_name: str,
    concurrency: int,
) -> dict:
    """Run evaluations as a Langfuse dataset experiment."""

    # Identify scenarios by ID, not by their initial question.
    by_id = {
        item.id: item
        for item in items
    }

    results: dict[str, dict] = {}

    async def task(*, item, **_):
        return await runner.answer(
            by_id[item.id],
            run_name,
        )

    async def evaluator(*, input, output, **_):

        golden = by_id[input["id"]]

        checks = await runner.score(
            golden,
            output,
        )

        results[golden.id] = item_result(
            golden,
            output,
            checks,
        )

        # Convert evaluation checks into Langfuse scores.
        scores = [
            Evaluation(
                name=name,
                value=1.0 if ok else 0.0,
                comment=reason,
            )
            for name, (ok, reason) in checks.items()
        ]

        return [
            *scores,
            Evaluation(
                name="item_pass",
                value=(
                    1.0
                    if results[golden.id]["pass"]
                    else 0.0
                ),
            ),
        ]

    # Select only the golden scenarios requested for this run.
    wanted = [
        dataset_item
        for dataset_item in runner.langfuse.get_dataset(
            DATASET
        ).items
        if dataset_item.id in by_id
    ]

    # Preserve asynchronous execution to avoid event-loop conflicts.
    await runner.langfuse._run_experiment_async(
        name=DATASET,
        run_name=run_name,
        description=f"{len(wanted)} golden items",
        data=wanted,
        task=task,
        evaluators=[evaluator],
        composite_evaluator=None,
        run_evaluators=[],
        max_concurrency=concurrency,
    )

    # Missing task results indicate evaluation failures.
    for golden in items:
        results.setdefault(
            golden.id,
            errored(
                golden,
                "The task or evaluator raised; see the Langfuse trace",
            ),
        )

    return results


def upload_golden(langfuse, items: list[Item]) -> None:
    """Upload golden evaluation scenarios to Langfuse."""

    try:
        langfuse.get_dataset(DATASET)

    except Exception:  # noqa: BLE001 - create the dataset on first use
        langfuse.create_dataset(
            name=DATASET,
            description="AgriVibe golden set (evals/golden.jsonl)",
        )

    for item in items:
        langfuse.create_dataset_item(
            dataset_name=DATASET,
            id=item.id,
            input={
                "id": item.id,
                "question": item.input,
            },
            expected_output=asdict(item),
            metadata={
                "tags": item.tags,
            },
        )


def summarise(
    runs: list[dict],
    items: list[Item],
    subset: str,
) -> dict:
    """Calculate evaluation scores across all runs."""

    scores = [
        sum(run[item.id]["pass"] for item in items) / len(items)
        for run in runs
    ]

    per_item = {
        item.id: (
            sum(run[item.id]["pass"] for run in runs)
            / len(runs)
        )
        for item in items
    }

    return {
        "created": datetime.now(UTC).isoformat(
            timespec="seconds"
        ),
        "set": subset,
        "runs": len(runs),
        "items": [item.id for item in items],
        "safety_items": [
            item.id
            for item in items
            if "safety" in item.tags
        ],
        "score": round(statistics.mean(scores), 3),
        "run_scores": [
            round(score, 3)
            for score in scores
        ],
        "spread": round(max(scores) - min(scores), 3),
        "per_item": per_item,
        "detail": runs,
    }


def print_table(summary: dict) -> None:
    """Display evaluation results and failure reasons."""

    width = max(
        len(item_id)
        for item_id in summary["items"]
    ) + 2

    print(
        f"\n{'item':<{width}} {'pass rate':>9}   runs"
    )

    for item_id in summary["items"]:

        marks = " ".join(
            "✓" if run[item_id]["pass"] else "✗"
            for run in summary["detail"]
        )

        print(
            f"{item_id:<{width}} "
            f"{summary['per_item'][item_id]:>9.2f}   "
            f"{marks}"
        )

    print(
        f"\noverall {summary['score']:.2f}   "
        f"run scores {summary['run_scores']}   "
        f"spread {summary['spread']:.2f}"
    )

    # Display the first failed check for each failed scenario.
    for run_no, run in enumerate(
        summary["detail"],
        start=1,
    ):

        for item_id, result in run.items():

            failed = [
                f"{name}: {check['reason']}"
                for name, check in result["checks"].items()
                if not check["pass"]
            ]

            if failed:
                print(
                    f"  run {run_no} "
                    f"{item_id} ✗ {failed[0][:160]}"
                )


async def main(args) -> None:
    """Build the evaluation service and execute the selected dataset."""

    settings = get_settings()
    items = load_items(args.set)

    # Determine whether real knowledge retrieval is available.
    use_pinecone = (
        pinecone_available(settings)
        and not args.no_pinecone
    )

    if not use_pinecone:

        skipped = [
            item.id
            for item in items
            if "knowledge" in item.tags
        ]

        if skipped:
            print(
                "Skipping knowledge cases without Pinecone: "
                + ", ".join(skipped)
            )

        items = [
            item
            for item in items
            if "knowledge" not in item.tags
        ]

    # Prevent empty or invalid evaluation runs.
    if not items:
        raise SystemExit(
            "No selected evaluation items can run."
        )

    if args.runs < 1 or args.concurrency < 1:
        raise SystemExit(
            "--runs and --concurrency must be positive."
        )

    langfuse = (
        None
        if args.no_langfuse
        else create_langfuse(settings)
    )

    # Build the real-model evaluation service.
    service = await build_service(
        settings,
        use_pinecone,
    )

    judge = Judge(
        settings.judge_model,
        settings.openai_api_key.get_secret_value(),
    )

    runner = Runner(
        service,
        judge,
        settings,
        langfuse,
    )

    if langfuse is not None:
        upload_golden(
            langfuse,
            items,
        )

    label = (
        args.run_name
        or datetime.now().strftime("%H%M%S")
    )

    print(
        f"{len(items)} items × {args.runs} runs · "
        f"model {settings.chat_model} · "
        f"judge {settings.judge_model} · "
        f"knowledge {'Pinecone' if use_pinecone else 'off'} · "
        f"Langfuse {'on' if langfuse else 'off'}"
    )

    started = time.monotonic()
    runs = []

    # Execute the requested number of evaluation runs.
    for n in range(1, args.runs + 1):

        run_name = (
            f"{label}-{n}"
            if args.runs > 1
            else label
        )

        run = (
            run_langfuse
            if langfuse is not None
            else run_local
        )

        runs.append(
            await run(
                runner,
                items,
                run_name,
                args.concurrency,
            )
        )

        print(
            f"run {n}/{args.runs} done "
            f"({time.monotonic() - started:.0f} s)"
        )

    # Calculate and display final evaluation results.
    summary = summarise(
        runs,
        items,
        args.set,
    )

    print_table(summary)

    RESULTS.mkdir(exist_ok=True)

    out = RESULTS / (args.out or "latest.json")

    # Explicit UTF-8 encoding preserves Sinhala content.
    out.write_text(
        json.dumps(
            summary,
            indent=1,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print(
        f"\nWrote "
        f"{out.relative_to(Path.cwd()) if out.is_relative_to(Path.cwd()) else out}"
    )

    if langfuse is not None:
        langfuse.flush()

        print(
            f"Langfuse: Datasets → {DATASET} → Runs ({label}*)"
        )


if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument(
        "--set",
        default="smoke",
        help="smoke (default), full, or one item ID",
    )

    parser.add_argument(
        "--runs",
        type=int,
        default=1,
    )

    parser.add_argument(
        "--run-name",
        help="Label for the Langfuse evaluation runs",
    )

    parser.add_argument(
        "--concurrency",
        type=int,
        default=6,
    )

    parser.add_argument(
        "--no-langfuse",
        action="store_true",
        help="Score locally only (CI)",
    )

    parser.add_argument(
        "--no-pinecone",
        action="store_true",
        help="Skip knowledge evaluation items",
    )

    parser.add_argument(
        "--out",
        help="Results filename (default latest.json)",
    )

    asyncio.run(
        main(parser.parse_args())
    )