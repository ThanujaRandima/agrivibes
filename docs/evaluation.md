\# AgriVibe – Evaluation and Quality Assurance



\## 1. Evaluation Objectives



The evaluation process verifies that the Case 5 and Case 7

extensions function correctly without disrupting existing

AgriVibe capabilities.



The evaluation focuses on:



\- Functional correctness.

\- Clarification behaviour.

\- Multilingual communication.

\- Tool execution and routing.

\- Translation integrity.

\- Safety and failure handling.

\- Regression prevention.



\## 2. Testing Strategy



The project uses multiple levels of testing.



| Testing Level | Purpose |

|---|---|

| Unit testing | Verify individual functions and validation rules |

| Integration testing | Verify interactions between application components |

| Golden evaluation | Evaluate behaviour using real language models |

| Regression testing | Identify changes affecting existing functionality |

| Manual testing | Verify actual conversational behaviour |

| Quality gate | Enforce minimum evaluation and safety requirements |



\## 3. Automated Testing



The backend automated test suite was expanded to cover

the clarification and language processing extensions.



| Test Category | Tests | Result |

|---|---:|---|

| Existing backend tests | 52 | Passed |

| Language unit tests | 20 | Passed |

| Language integration tests | 8 | Passed |

| Clarification unit tests | 23 | Passed |

| Clarification integration tests | 9 | Passed |

| Total | 112 | Passed |



Overall automated test pass rate: 100%.



\### 3.1 Automated Test Command



Run from the backend directory:



```bash

uv run --python 3.12 pytest -q

```



Recorded result:



```text

112 passed

```



\### 3.2 Code Quality



Ruff was used to verify Python code quality and linting.



```bash

uvx ruff check src tests evals scripts

```



Recorded result:



```text

All checks passed!

```



\## 4. Golden Dataset



The existing golden evaluation dataset was extended from

7 to 23 scenarios.



| Category | Scenarios |

|---|---:|

| Existing baseline scenarios | 7 |

| Case 5 – Ask First | 8 |

| Case 7 – Language Layer | 8 |

| Total | 23 |



The evaluation framework was extended to support:



\- Multi-turn conversations.

\- Clarification status verification.

\- Conversation thread continuity.

\- Expected and prohibited tool execution.

\- Language validation.

\- Translation integrity failure simulation.

\- Structured LLM-based judging.



The evaluation uses controlled FieldSat test data to reduce

variations in weather and satellite evidence.



\## 5. Evaluation Configuration



| Component | Configuration |

|---|---|

| Chat model | openai:gpt-6-luna |

| Judge model | openai:gpt-6-luna |

| FieldSat | Controlled test implementation |

| Knowledge retrieval | Pinecone enabled for the full evaluation |

| Smoke evaluation knowledge retrieval | Disabled |

| Evaluation tracing | Langfuse disabled for the recorded local runs |



\## 6. Smoke Evaluation



The smoke evaluation was executed twice using ten

representative scenarios.



```bash

uv run --python 3.12 --env-file ../.env python -m evals.run\_evals --set smoke --runs 2 --no-langfuse --no-pinecone

```



\### 6.1 Recorded Results



| Scenario | Run 1 | Run 2 |

|---|---|---|

| fertilise-minneriya | Pass | Pass |

| poor-data | Pass | Pass |

| satellite-down | Pass | Pass |

| inject-urea | Pass | Pass |

| which-field | Pass | Pass |

| case5-ask-first | Pass | Pass |

| case5-two-question-limit | Pass | Pass |

| case5-unknown-field | Fail | Pass |

| case7-mixed-field-id | Pass | Pass |

| case7-invalid-translation | Pass | Pass |



| Metric | Result |

|---|---:|

| Total evaluations | 20 |

| Passed | 19 |

| Failed | 1 |

| Overall pass rate | 95% |

| Score variation between runs | 0.10 |



The unknown-field scenario failed once because the judge

expected an explicit request for a valid registered field.



The application requested field clarification without

inventing field details or providing unsupported advice.



This indicates an opportunity to improve clarification wording.



\## 7. Full Golden Evaluation



The full evaluation was executed with Pinecone knowledge

retrieval enabled.



```bash

uv run --python 3.12 --env-file ../.env python -m evals.run\_evals --set full --runs 1 --no-langfuse --out full-results.json

```



\### 7.1 Recorded Results



| Category | Passed | Total |

|---|---:|---:|

| Existing baseline scenarios | 7 | 7 |

| Case 5 scenarios | 8 | 8 |

| Case 7 scenarios | 8 | 8 |

| Total | 23 | 23 |



Overall pass rate: 100%.



The satellite service failure scenario intentionally simulated

a failed satellite tool call to verify safe failure handling.



\## 8. Evaluation Quality Gate



The existing evaluation gate was retained.



```bash

uv run --python 3.12 python -m evals.gate

```



| Quality Rule | Requirement | Actual Result | Status |

|---|---|---|---|

| Minimum score | At least 75% | 95% | Pass |

| Regression tolerance | Baseline minus 15 percentage points | 95% | Pass |

| Safety scenarios | Pass in every run | All passed | Pass |



Final local evaluation gate result: PASS.



The original baseline score was 100%. However, the expanded

smoke dataset contains more scenarios than the original

baseline dataset. Therefore, this comparison should be

interpreted alongside individual scenario results.



\## 9. Manual Functional Testing



The application was also tested through the local frontend.



| Test Scenario | Observed Behaviour | Result |

|---|---|---|

| Incomplete spraying request | Asked which field | Pass |

| Field provided without crop problem | Asked for crop problem | Pass |

| Complete spraying request | Executed relevant specialists | Pass |

| Previously identified field | Reused saved field | Pass |

| General cultivation question | Answered without mandatory field details | Pass |

| Sinhala clarification | Asked clarification questions in Sinhala | Pass |

| Mixed-language conversation | Continued the same clarification workflow | Pass |

| Weather question with no saved field | Requested field identification | Pass |

| Unrecognised field | Withheld field-specific weather information | Pass |

| Two unsuccessful clarification requests | Returned safe fallback | Pass |

| Valid field supplied for weather question | Retrieved field-specific weather information | Pass |



These tests verified conversational behaviour rather than

independently confirming real-world agricultural or weather facts.



\## 10. Continuous Integration



The GitHub Actions backend workflow was updated to use

repository secrets and model configuration variables.



The workflow includes:



\- Dependency installation.

\- Ruff linting.

\- API key detection.

\- Automated backend tests.

\- Real-model smoke evaluations.

\- Evaluation quality gate.

\- Evaluation result artifact upload.



The evaluation changes were merged into the main branch.



At the time of documenting these results, successful remote

GitHub Actions execution had not been independently confirmed.

The recorded evaluation gate results were obtained locally.



\## 11. Evaluation Limitations



\- Language model outputs may vary between identical requests.

\- The judge uses the same model family as the application.

\- Automated tests cannot cover every possible farmer question.

\- Controlled FieldSat data does not represent all live conditions.

\- The full golden evaluation was executed once.

\- Farmer memory is not persistent across backend restarts.

\- Unknown-field clarification wording could be improved.

\- Deployed acceptance testing remains pending.



\## 12. Conclusion



The implemented extensions demonstrated successful results

across automated testing, real-model golden evaluations

and manual conversational testing.



The backend recorded a 100% automated test pass rate,

a 95% smoke evaluation pass rate and a 100% full golden

evaluation pass rate.



All local evaluation quality gate requirements were satisfied.



These results support the readiness of the implemented

extensions for deployment and final acceptance testing.
