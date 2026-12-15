# Agentic AI Lab Portfolio

Shubhashish Garimella (24215225) · B.Sc. Data Science and AI, VI Semester · BDA403-6N Agentic AI

All labs follow one application: **QualityLens**, an assistant that helps quality engineers at small manufacturing plants check whether a process is stable and capable (statistical process control). Each lab adds a layer. Labs 7, 8 and 10 and LCAs 4 and 5 are the exceptions: they use the campus scenarios set in their briefs.

| Work | Folder | What it adds |
|---|---|---|
| 1 | [`Lab01-Custom-Gemini-Assistant`](Lab01-Custom-Gemini-Assistant) | Custom assistant (Gemini Skill) with a persona and instructions, refined over three versions from test results |
| 2 | [`Lab02-OpenAI-Chat-Completions`](Lab02-OpenAI-Chat-Completions) | Python assistant with the OpenAI SDK: secure keys, single and multi-turn chat, memory, exception handling |
| 3 | [`Lab03-FastAPI-DataScience`](Lab03-FastAPI-DataScience) | FastAPI service that does the SPC calculations as custom actions, with an OpenAPI specification |
| 4 | [`Lab04-SemanticKernel-FunctionChains`](Lab04-SemanticKernel-FunctionChains) | Semantic Kernel plugins and a service wrapper that chain load, clean, stability, capability and report into one automated workflow |
| 5 | [`Lab05-AutoGen-MultiAgent-GroupChat`](Lab05-AutoGen-MultiAgent-GroupChat) | AutoGen group chat of an Analyst, Developer, code Executor and Evaluator that plan, run and verify the analysis, with termination conditions and a consolidated answer |
| 7 | [`Lab07-BehaviorTrees-Campus-Delivery`](Lab07-BehaviorTrees-Campus-Delivery) | Behavior tree in py_trees for a campus delivery robot: selector priority for charging, blackboard state, Retry, Timeout and Inverter decorators, three tested scenarios |
| 8 | [`Lab08-GPT-Assistant-Control-Barriers`](Lab08-GPT-Assistant-Control-Barriers) | CampusBot help-desk assistant on Gemini with six tools, a control barrier layer (time, length, quota, privacy, ownership, step) checked before every action, confirmation for risky actions and an action log |
| 10 | [`Lab10-CampusBot-Prompt-Engineering-Rubrics`](Lab10-CampusBot-Prompt-Engineering-Rubrics) | CampusBot quiz generator: five prompt versions that each add one technique, a 5-criterion rubric, automatic JSON checks, human and LLM-as-judge scoring |
| LCA 2 | [`LCA-Activity-2-Groq-AI-Agent`](LCA-Activity-2-Groq-AI-Agent) | Data analysis agent with function calling on Groq's free API, plus a Semantic Kernel report combining native and semantic functions |
| LCA 4 | [`LCA-Activity-4-Behavior-Tree-Canteen-Robot`](LCA-Activity-4-Behavior-Tree-Canteen-Robot) | Behaviour tree for a canteen order robot built by back-chaining from the goal, with payment and allergen guardrails and a distance control barrier |
| LCA 5 | [`LCA-Activity-5-ExamMate-Memory-RAG-Plan`](LCA-Activity-5-ExamMate-Memory-RAG-Plan) | Plan for an exam help-desk bot: persona, four memory types and compression, chunking and semantic search, a conversational RAG pipeline, prompt scoring and a deployment plan |

No API keys are stored in this repository. Keys are read from Colab Secrets or environment variables.
