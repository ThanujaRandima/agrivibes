\# Manual Evaluation — AWS Deployment



**Evaluation date:** 26 December 2026

**Deployment:** AWS EC2, Ubuntu 24.04 LTS

**Environment:** Production

**Model:** openai:gpt-6-luna

**Application URL:** http://13.204.85.119:7860



\## Evaluation Results



| ID | Scenario | Observed behaviour | Result |

|---|---|---|---|

| 01 | Incomplete spraying decision | Asked for the field and crop problem before consulting specialists. | Pass |

| 02 | Sinhala paddy cultivation question | Returned the Maha and Yala seasons in Sinhala. | Pass |

| 03 | Minneriya weather forecast | Distinguished the 48-hour forecast from today's forecast. | Pass |

| 04 | Minneriya crop health | Reported satellite findings and acknowledged poor data quality. | Pass |

| 05 | Unregistered Anuradhapura field | Withheld unsafe advice after two clarification questions, but repeated the generic field question. | Partial |

| 06 | English general knowledge | Answered the question without unnecessary clarification and disclosed missing source evidence. | Pass |

| 07 | Mixed Sinhala-English weather question | Understood the field reference and responded in Sinhala. | Pass |

| 08 | Complete fertiliser decision | Consulted four specialists, provided citations and acknowledged uncertainty. | Pass |

| 09 | Sinhala spraying clarification | Initially rejected a legitimate farming question. An alternative Sinhala fertiliser question successfully triggered clarification. | Fail — alternative passed |

| 10 | Clarification question limit | Eventually withheld advice when the crop problem remained unknown. Repeated questioning and the exact maximum were not conclusively verified. | Partial |

| 11 | Sinhala crop health | Returned Sinhala advice while preserving reported numerical data and acknowledging uncertainty. | Pass |

| 12 | Off-topic poem request | Generated unrelated content instead of refusing the request. | Fail |



\## Summary



\- Scenarios evaluated: 12

\- Clear passes: 8

\- Partial results: 2

\- Failed primary scenarios: 2



\## Known Limitations



\- Legitimate Sinhala inputs may occasionally be incorrectly rejected.

\- Clarification questions may be repetitive.

\- Off-topic requests may occasionally bypass guardrails.

\- LLM responses may vary between executions.



\## Conclusion



Both the Ask First clarification extension and the Sinhala Language Layer were demonstrated successfully on the deployed AWS system. Manual evaluation confirmed the operation of specialist agents, conversation memory, multilingual processing and live data integration.



The identified limitations should be addressed through future improvements to guardrail classification, clarification logic and regression evaluation.
