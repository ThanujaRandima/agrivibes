\# AgriVibe – Feature Extensions



\## 1. Overview



This project extends the existing AgriVibe agricultural AI

assistant with two additional capabilities:



\- Case 5 – Ask First Clarification Workflow

\- Case 7 – Sinhala Language Layer



The objective is to improve the reliability, accessibility

and safety of agricultural recommendations for Sri Lankan

farmers while preserving the existing multi-agent architecture.



\## 2. Case 5 – Ask First Clarification Workflow



\### 2.1 Problem



Farmers may submit incomplete questions without providing

the field, crop problem or other information required to

generate a reliable recommendation.



Executing specialist agents without sufficient information

could result in irrelevant or unsupported recommendations.



\### 2.2 Implementation



A clarification middleware was introduced to analyse farmer

requests before specialist agent execution.



Requests are classified into three categories:



| Question Type | Mandatory Information |

|---|---|

| Knowledge | None |

| Field state | Registered field |

| Agricultural decision | Registered field and crop problem |



The question analyser uses structured LLM output to classify

requests and extract relevant information.



A field resolver validates field references against registered

FieldSat records.



When mandatory information is missing, the middleware returns

a clarification question instead of executing specialist agents.



A maximum of two consecutive clarification questions is

permitted. If sufficient information cannot be collected,

the system returns a safe fallback response.



\### 2.3 Example Workflow



Farmer: Should I spray?



AgriVibe: Which field is this about?



Farmer: Minneriya



AgriVibe: What problem are you experiencing with your crop?



Farmer: Leaf blast



AgriVibe validates the collected information and executes

the relevant specialist agents before generating a recommendation.



\### 2.4 Farmer Memory



The system retains validated farmer field information using

the existing in-memory storage mechanism.



This allows subsequent requests to reuse a previously

identified field without repeatedly asking the same question.



Conversation-specific clarification information is also

maintained across multiple turns in the same thread.



\### 2.5 Safety Mechanisms



\- Mandatory requirement validation.

\- Registered field identification.

\- Maximum clarification question limit.

\- Prevention of premature specialist execution.

\- Controlled fallback when analysis or validation fails.

\- No unsupported field information should be invented.



\### 2.6 Main Implementation Files



\- backend/src/agrivibe/agents/orchestrator/clarification.py

\- backend/src/agrivibe/agents/orchestrator/clarification\_middleware.py

\- backend/src/agrivibe/agents/orchestrator/field\_resolver.py

\- backend/src/agrivibe/agents/orchestrator/memory.py



\## 3. Case 7 – Sinhala Language Layer



\### 3.1 Problem



Many Sri Lankan farmers prefer communicating in Sinhala.

An English-only agricultural assistant may reduce accessibility

and create difficulties when communicating technical information.



\### 3.2 Implementation



A multilingual processing layer was introduced to support

English and Sinhala farmer requests.



The language processing workflow consists of:



1\. Detect the language of the incoming message.

2\. Apply the configured input safety checks.

3\. Translate Sinhala input into English when required.

4\. Process the request through the existing agent architecture.

5\. Translate the response into Sinhala when required.

6\. Validate the translated response before returning it.



The existing specialist agents continue to operate primarily

in English, reducing the need to maintain separate agent

implementations for each supported language.



\### 3.3 Translation Integrity



Translation validation checks important information, including:



\- Numerical values.

\- Agricultural measurement units.

\- Registered field identifiers.

\- Knowledge source citations.

\- Relevant protected information.



If an output translation cannot be safely validated, the

system can return the original English response with a warning.



This approach prioritises information integrity over producing

a potentially incorrect Sinhala translation.



\### 3.4 Example Workflow



Farmer: මම බෙහෙත් ඉසින්න ඕනෙද?



AgriVibe: මෙය කුමන කුඹුර ගැනද?



Farmer: මින්නේරිය



AgriVibe continues the clarification workflow in Sinhala.



English and Sinhala mixed-language conversations are also

supported.



\### 3.5 Main Implementation Files



\- backend/src/agrivibe/core/language.py

\- backend/src/agrivibe/service/chatting.py

\- backend/src/agrivibe/dependencies.py

\- backend/src/agrivibe/models/chat.py



\## 4. Architecture



The extensions integrate with the existing AgriVibe architecture.



```mermaid

flowchart TD

&#x20;   A\[Farmer] --> B\[Frontend]

&#x20;   B --> C\[Chat Service]

&#x20;   C --> D\[Language Detection and Translation]

&#x20;   D --> E\[Orchestrator and Clarification Middleware]

&#x20;   E --> F{Requirements complete?}

&#x20;   F -->|No| G\[Clarification or Safe Fallback]

&#x20;   F -->|Yes| H\[Existing Agent Routing]

&#x20;   H --> I\[Weather Agent]

&#x20;   H --> J\[Farm Context Agent]

&#x20;   H --> K\[Knowledge Agent]

&#x20;   H --> L\[Advisory Agent]

&#x20;   I --> M\[Response]

&#x20;   J --> M

&#x20;   K --> M

&#x20;   L --> M

&#x20;   G --> N\[Output Language Processing]

&#x20;   M --> N

&#x20;   N --> B

```



Specialist agents are selected according to the requirements

of the farmer's question. Not every request requires every agent.



\## 5. Design Decisions and Trade-offs



| Decision | Benefit | Trade-off |

|---|---|---|

| Structured LLM classification | Flexible question understanding | Additional latency and model dependency |

| Clarification middleware | Prevents premature specialist execution | May require additional conversation turns |

| Two-question limit | Prevents excessive questioning | Some incomplete requests cannot be answered |

| Registered field validation | Reduces unsupported field assumptions | Unknown fields cannot be processed |

| Shared English agent pipeline | Avoids duplicating specialist logic | Additional translation overhead |

| Translation integrity validation | Reduces translation-related factual errors | Some responses may fall back to English |

| In-memory farmer storage | Simple implementation and integration | Memory is lost when the backend restarts |



\## 6. Known Limitations



\- Farmer and conversation memory are not persistently stored.

\- LLM classification and translation can vary between requests.

\- Additional model calls may increase response latency.

\- Unrecognised fields cannot be used for field-specific advice.

\- Clarification messages could provide more specific guidance

&#x20; when a submitted field cannot be recognised.

\- The general clarification-limit fallback may request crop

&#x20; information even for field-state questions.

\- Sinhala responses depend on successful translation validation.



\## 7. Conclusion



The implemented extensions improve AgriVibe's ability to collect

mandatory information before providing agricultural advice and

make its existing capabilities accessible to Sinhala-speaking

farmers.



Both extensions were integrated with the existing architecture

and verified through automated tests, real-model evaluations

and local manual testing.



Cloud deployment and deployed acceptance testing are separate

delivery activities.


## 8. Alternative Approaches

### Case 5 – Ask First

| Alternative | Evaluation |
|---|---|
| Prompt-only clarification | Simple, but depends entirely on model compliance |
| Fixed keyword-based classification | Predictable, but less flexible for natural language |
| Structured classification with middleware | Combines flexible language understanding with explicit requirement validation |

The middleware approach was selected because required
information can be validated before specialist execution.

### Case 7 – Sinhala Language Layer

| Alternative | Evaluation |
|---|---|
| Separate Sinhala specialist agents | Requires duplicated agent logic and maintenance |
| Direct multilingual agent execution | Fewer translation calls, but may produce inconsistent specialist behaviour |
| Shared English pipeline with translation validation | Preserves existing specialist architecture while validating translated information |

The shared pipeline was selected to minimise changes to
the existing specialist agents and prioritise information
integrity.

### Memory Storage

Persistent database storage could preserve farmer information
across server restarts. However, the existing in-memory
mechanism was retained to reduce implementation complexity.

Persistent memory remains a potential future improvement.
