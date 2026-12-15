# LCA Activity 5: Memory, RAG, Persona and Deployment for a Campus Assistant

**ExamMate: a planned exam help-desk bot with memory, conversational RAG and a deployment plan**

| | |
|---|---|
| Student | Shubhashish Garimella |
| Registration number | 24215225 |
| Class | B.Sc. Data Science and Artificial Intelligence, VI Semester |
| Course | BDA403-6N Agentic AI, Unit 5 |
| Assistant | A. Exam Help Bot (the brief asks for a campus assistant) |
| PDF report | [`report/24215225_Shubhashish_Garimella_LCA5.pdf`](report/24215225_Shubhashish_Garimella_LCA5.pdf) |

---

## 1. Assistant and persona (Steps 1 and 2)

**ExamMate** answers questions about exam dates and halls, hall rules, attendance eligibility and lab submission rules, only from the department's official documents.

| | |
|---|---|
| Role | Exam and assessment help-desk assistant for B.Sc. Data Science and AI |
| Users | 6BDA students; faculty and the exam cell |
| Tone | Calm, short and exact; reassuring when a student is anxious |
| Must | Answer only from official documents with (file, page); say "I don't know" when not found; set reminders asked for |
| Never | Reveal another student's records; guess dates, rooms or rules; help with cheating |

## 2. Memory (Step 3)

| Type | Example | Stored in |
|---|---|---|
| Short-term | "it" in a follow-up means the exam just discussed | Chat history of the last 10 messages |
| Long-term semantic | "Basic non-programmable calculators are permitted" | Chroma vector database |
| Episodic | Abel asked about a late lab and an exam reminder | Per-student summaries in SQLite |
| Procedural | How to check exam eligibility step by step | System prompt and a `check_eligibility()` tool |

Compressed memory of the sample chat (35 words): *"Abel, 6BDA. Agentic AI exam: 12 March, 10 AM, Block C; basic non-programmable calculator allowed. Missed one lab: late labs lose 1 mark per day; told to email faculty. Set reminder for 11 March about the exam."*

## 3. Chunking and semantic search (Steps 4 and 5)

Fixed 20-word chunks cut across topics ("Attendance" is cut off from its rules, and "Labs must be submitted on GitHub" loses its heading). Splitting by heading gives three complete chunks (Exam, Attendance, Lab rules), so each retrieved chunk answers a question on its own.

For "Can I take my phone into the exam?" the ranking is Exam Rules, then Attendance Rules, then Lab Rules. Embeddings place "phone" near "mobile phones" and "take into the exam" near "not allowed in the hall", so the right chunk wins without shared keywords.

## 4. RAG pipeline (Step 6)

![RAG pipeline](rag_pipeline.png)

PyPDFLoader → RecursiveCharacterTextSplitter (by heading) → all-MiniLM-L6-v2 → Chroma (file and page metadata) → retriever (k = 4, MMR) → v2 prompt + Gemini Flash → answer with source.

Pattern: **Conversational RAG**, because students ask short follow-ups ("Which block?") that must be rewritten with the chat history before retrieval.

## 5. Prompt engineering (Step 7)

| Prompt | Grounded | Cites source | Handles unknown | Total |
|---|---|---|---|---|
| v1: "Answer the student's question using these documents" | 0 | 0 | 0 | 0 / 3 |
| v2: role, answer only from context, cite (file, page), fixed "I don't know" reply | 1 | 1 | 1 | 3 / 3 |

## 6. Deployment plan (Step 8)

| | |
|---|---|
| Runs on | Hugging Face Spaces (free CPU) with a Streamlit chat page |
| Cost | Free-tier Gemini Flash, local embeddings, Chroma on disk, cached common answers |
| Document updates | Exam cell adds PDFs to a shared folder; nightly re-index of changed files only |
| Monitoring | Thumbs-down and "I don't know" answers weekly, response time above 5 s, cited sources |
| Privacy | Only public rules indexed, college Google sign-in, summaries deleted after the semester, no student ID sent to the LLM |

## 7. Files

```
LCA-Activity-5-ExamMate-Memory-RAG-Plan/
├── report/24215225_Shubhashish_Garimella_LCA5.pdf   submitted report (Steps 1 to 8)
├── rag_pipeline.png                                  Step 6 pipeline diagram
└── README.md
```

Step 9 (posting the pipeline in the Classroom stream and two peer replies) is done in Classroom.
