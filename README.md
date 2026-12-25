# AI University Help Desk | Chat - v2 

A prototype chat assistant for university students. It answers common questions, uses each student's own (fictional) data, creates help tickets and hands the conversation over to staff.

This is a student course project for **INF451**. It is **not an official SDU service**, and **all data in it is fictional** (students, balances, grades, tickets, advisors). The only real values are the student IDs of the team's own four demo accounts, used with the team's consent; every other demo student has a made-up ID.

Developed by a student team as part of INF451.

**Live demo:** https://ai-helpdesk-v2.netlify.app/

**Stable version(without backend):** https://ai-university-helpdesk.netlify.app/

**Backend (v2):** https://helpdesk-v2-api-7ct2.onrender.com · API documentation (Swagger): https://helpdesk-v2-api-7ct2.onrender.com/docs

**What is new in v2:** a real backend. Sign-in, tickets, the live chat with staff and AI mode go through a Python **FastAPI** server with a **PostgreSQL** database (Neon). Without the server the site still opens and works in the browser as in v1. See [Architecture (v2)](#architecture-v2).

## Features

**Student side**
- Chat assistant that answers in the language of the question (English, Kazakh, Russian), with a source for every answer
- Question understanding in plain JavaScript: text normalisation (including Kazakh letters), a synonym, slang and transliteration dictionary per topic ("эдд дроп", "вайфай не ловит", "мен грантпын ба"), typo tolerance (Levenshtein distance) and similarity scoring against every question variant in the knowledge base; confident matches are answered, close ones get "Did you mean…?" buttons, the rest are logged as unanswered
- Helpful / Not helpful rating under every answer with an optional short comment; each rating is saved with the question, the answer and the time
- Visitor mode ("Continue as visitor"): general questions, FAQ and the campus map without an account; visitor ratings are stored anonymously, personal features ask the visitor to sign in
- Personal answers from the signed-in student's data: course registration check (holds and prerequisites, with the seats of each planned course; a course by its code, "can I register for INF340?" / "CS201 курсына тіркеле аламын ба", gives its prerequisites, holds and free seats of Spring 2027 and says when there are no free seats; a hold comes with the office that clears it: Finance with room, hours and contacts, or the Library), tuition balance and state grant status (a merit scholarship with its amount per month and the next payment date; a balance comes with the accepted payment methods, and "how can I pay" / "как оплатить" / "қалай төлеуге болады" lists them for anyone: card in the Student Portal, bank transfer by the invoice, the card terminal of the Finance office; no bank details are shown), advisor appointments from the advisors' shared calendar (Tuesday and Thursday, 10:30, 14:00, 15:30, two weeks ahead; a slot taken by another student is not offered; "Thursday at 2 PM" / "в четверг в 15:30" books that slot if it is open, otherwise the next open slot is offered; the newest data is read at the booking, so two students cannot take the same slot)
- FAQ page with search; the chat bot uses the same answers
- Campus map and room finder: ask "Where is room F305?" (also in Kazakh and Russian) and get building, floor, room type, nearest entrance and a hint; for a number without a building ("room 305") the bot asks which building, and for a near miss ("H1") it suggests the existing room; the room card also says what is nearby ("Canteen, opposite block F")
- Campus map page: our own simplified drawing of the real campus layout (schematic, not to scale): the (wide) main corridor from south to north with blocks I, H, G, F, E, D and the Library north of D; four two-storey barrels (lecture halls) in a zigzag from north to south: A1/A2 at the north end, B1/B2 opposite the Library and block D, C1/C2 opposite blocks D and E, D1/D2 opposite block E (D1, D2 are barrel rooms, not rooms of block D); the Canteen and Market opposite F; the Print center, Table tennis & chess and an exit to the street opposite G; the Main exit at the north end of the corridor and the South exit at its south end; the lecture halls H01–H03 opposite block H and I109–I111, I209–I211, I309–I311 opposite block I; small entrances between every two neighbouring blocks (D–E, E–F, F–G, G–H, H–I), which are also the nearest entrance of each block; the Medical point between blocks G and H; Student House west of the main building, SDU Life south of it, the Security Office (Lost & Found) next to the exit to the street opposite block G. Labels in three languages, a legend (block, lecture hall, service, entrance, separate building); a click on a block, barrel or place opens its card, and the search field takes a room number or a place name
- Campus places in the chat: "Where is the library?", "где столовая", "где поесть", "где распечатать", "где медпункт", "асхана қайда", "кітапхана қайда", "где поиграть в теннис", "как выйти на улицу" → where the place is and **Show on map**; the descriptions are knowledge base entries; no opening hours are shown because the map has none; a place that is not on the map (gym) is not invented
- Similar-question suggestions while typing in the chat, and a "Help Desk is typing…" indicator
- IT self-help: password reset, Wi-Fi and portal steps with "Did this help?"; the password answer has a **Reset password** button to a demo self-service reset page inside the site (only the student ID is asked, never a password, and the page does not reveal whether an ID exists) and reminds the user never to type a password in the chat; if the steps did not help, the IT Support ticket includes the steps already tried, shown to the student and in the staff ticket drawer
- Help tickets with status tracking, staff replies and a 1–5 star rating of resolved tickets
- Study room booking: "Book a room for 4 people tomorrow at 14:00", "забронируй комнату на завтра в 14:00 на 4 человека", "ертең 14:00-ге 4 адамға бөлме" → the bot takes the number of people, the day and the time (hourly slots 9:00–20:00, 2 hours by default, 1–3 hours), shows the free rooms that are big enough (library rooms L-101, L-102, L-204, L-205, L-301 for 2–8 people and the study rooms I209, I309 of the campus map), books the chosen room after **Confirm** and answers with the room, the date, the time and **Show on map**; the booking is in **My bookings** with **Cancel** (confirmed on the page). A room that is taken gets "already taken" with another free room or the nearest free time; the newest data is read again at the confirmation, so two students who chose the same room and time in two tabs cannot both book it (the second gets "no longer free" and an alternative); a student has at most 2 active bookings and the bot explains why a third is not made. Demo bookings of other students are dated from today; L-204 is free tomorrow 14:00–16:00. Students only; a visitor is asked to sign in
- My data (user menu): what is stored about the user and where (profile, conversations, answer ratings, the question log, tickets, housing and Lost & Found requests, bookings, appointments, notifications, settings), with the number of records; a short retention policy marked as an example; **Delete history** asks "Delete all N conversations? This cannot be undone." and deletes the user's conversations and answer ratings (and the user's ID in the question log), while tickets, requests and bookings stay; **Cancel** deletes nothing. The bot answers "delete my data", "удали мою историю", "какие данные обо мне хранятся", "менің деректерім" with a button to My data and deletes nothing itself; a visitor is told that nothing is saved
- Live chat with staff: **Talk to staff** puts the student in the staff queue with the conversation so far and the student's language; staff replies appear in the student's chat (the two tabs share the browser storage), and the student or staff can end the chat. Live chat hours are Mon–Fri 9:00–18:00; outside them the student is told that staff are unavailable and a ticket is started instead
- Advisor appointment booking with reminders
- Conversation history: every chat session of a signed-in student (and of staff in Test assistant) is saved as a conversation; a new one starts after signing in or with **New chat**. The **History** page lists the user's own conversations with date and first question, newest first, searches all messages for a keyword and highlights it, opens a conversation with all its messages, cards and sources (read-only) and offers **Continue this chat** and **Delete** (confirmed on the page). Each demo student has 2–3 earlier conversations, including an add/drop question a week ago. The bot answers "show my history", "мои прошлые вопросы", "история переписки", "менің сұрақтарым", "what did I ask about add/drop". Visitors' chats are not saved; History asks them to sign in
- Notification bell (staff reply, status change, appointment reminder, tuition reminder 7 days before the deadline, absence warnings, housing request status, a possible match for a lost item); reminders can be turned off in the user menu or by asking in the chat
- Ticket status in the chat ("where is my ticket"): number, office and status of the student's own latest tickets
- Class and exam schedule in the chat ("What classes do I have tomorrow?", "где у меня пара", "ертеңгі сабақтарым", "my schedule this week", "когда экзамен по INF451"): the signed-in student's classes for a day, the week, one course or the next class, with time, room of the campus map (**Show on map**) and the teacher from the directory; final exams with date, time and room, and for an exam that is not published yet (INF451) where and by when the Registrar publishes it; a visitor gets the general answer
- Document requests: "I need an enrollment certificate for the military office", "нужна справка с места учебы на казахском, 2 экземпляра", "анықтама керек" → a card with the document (enrollment certificate, transcript copy, student status letter), the language and the number of copies (changeable), then **Confirm** → request DR-1003… sent to the Registrar with the ready date (3 working days); "Is my certificate ready?" / "готова ли моя справка" shows the status (Submitted → In progress → Ready for pickup) and, when ready, the Registrar room and hours; the student is notified in the bell when staff change the status
- Grades and transcript in the chat ("What is my GPA?", "мои оценки", "менің бағаларым", "оценка по INF451"): a card with course, grade and credits, the GPA and the total credits earned, for all courses or for one; a final grade that is not posted yet comes with the official posting deadline (28.12.2026)
- Attendance in the chat ("How many classes have I missed?", "пропуски", "сабақ босаттым", "сколько я пропустил по INF451"): absences, limit and absences left for every current course or for one
- Absence warnings in the notification bell: when 2 or fewer absences are left before the limit (with the course and the limit), and a separate warning when the limit is exceeded
- Library: search the catalog by title, author or course ("Is 'Clean Code' available?", "книги по INF451", "kitap bar ma") for available copies and the shelf, or "not available" with the nearest return date; "My books" lists the user's loans with due dates and marks overdue ones, and explains that an overdue book blocks registration (library hold); visitors can search the catalog, "My books" needs a sign-in
- Dormitory requests: "The light in my room does not work", "в общаге не работает свет", "жатақханада кран сынды" → the bot suggests a type (repair, room change, other), fills in the student's Student House block and room, asks to confirm and gives a request number (H-…); "What is the status of my repair request?" shows the status (Submitted → In progress → Done) and the last update; a student who does not live in a dormitory is told why and gets the Housing Office contacts; "wifi в общаге" still answers about Wi-Fi
- Office directory: room on the campus map, hours, phone and email for every office, with "Closed now, opens at…" outside working hours; the Security Office (Lost & Found desk) is a place of the map with hours and security@university.demo, no phone
- Lost & Found: "I lost a black backpack in the canteen yesterday", "потерял рюкзак в столовой", "асханада сөмкемді жоғалттым" → the bot takes the item, the colour, the place (only places, blocks and rooms of the campus map) and the date (today, yesterday, a weekday, a date), asks for what is missing (no request without the place and the date), takes the contact from the student's account (a visitor gives an email) and creates request LF-1002…; "I found someone's phone" / "Я нашёл чужой телефон" → bring it to the Security Office; "status of my request LF-1002" → not found yet, or "a similar item has been found" with the office, its place, hours and what to bring (an ID). A found item is matched by type, colour, place and date, and the owner gets a notification in the bell. Users never see the list of found items, and nothing about a personal document (ID card, passport) is ever shown: only "a matching document may have been found — come to the Security Office with your ID"; another user's request number gets "not found"
- Campus events ("What events are on campus this week?", "события на этой неделе", "осы аптадағы іс-шаралар", "что будет в пятницу", "When is the hackathon?"): event cards with date, time and place from the campus map, a **Register** button (registration inside the site with a confirmation; a visitor's registration lasts until the page is closed) and **Show on map**; demo dates are counted from today, so there are always events this week and later, and past events are never shown as upcoming
- Student clubs ("Is there a programming club?", "есть ли клуб программирования", "бағдарламалау үйірмесі бар ма"): description, meeting day, time and place, contact person with a name@university.demo email; a club that does not exist gets "not found" and the list of clubs
- Teacher contacts and office hours ("When are office hours for INF451?", "консультация по INF451", "почта Темирбаевой", "оқытушының поштасы"): search by teacher name or course code; a signed-in student's "my INF451 teacher" is found from the student's own schedule, all teachers of a course are shown, and a teacher who does not teach the course is never returned; email, office on the campus map (with **Show on map**) and office hours, no phone numbers; an unknown teacher gets "Teacher not found" and the Dean's Office contacts
- Dashboard with deadlines, recent tickets and quick actions; announcement banners
- First-login guided tour (can be replayed from the user menu)

**Staff side**
- Kanban ticket board (Open / In progress / Resolved / Closed) with priority (Low / Medium / High) and a 24-hour reply SLA with an "Overdue" marker; every card shows the student's name, programme and year of study, and the board can be filtered by programme and by year
- Analytics also shows students' tickets and live chats by programme and by year of study
- Test assistant: a chat with the bot for checking answers (including the library catalog and the staff member's own library books); ratings go to the Review queue marked Staff, questions are not counted in Analytics
- Ticket drawer with the conversation, status and priority controls, and reply field
- Review queue: answers rated "Not helpful" with the question, answer, comment and time, and a "Mark reviewed" button
- Analytics with a period filter (Today / Last 7 days / Last 30 days / All time): questions asked, share of unanswered questions, tickets, escalations to staff, average rating, top 5 questions and an "Unanswered & not helpful" list with a "Create FAQ entry" button; only aggregated data, no student names or IDs
- Knowledge base: FAQ, office, event, club, teacher and campus place entries with search, Add / Edit / Archive; events, clubs and teachers have their own fields (date and time, place from the campus map, contact person, courses, office, office hours), and a place outside the map, an email not of the form name@university.demo or a phone number blocks publishing; an entry is published only when the question and the answer are filled in English, Kazakh and Russian; every change is kept as a version with author and date, with "Roll back"; the bot and the FAQ page use the published entries right away
- Staff sections open by address (for example `#analytics`, `#livechat`, `#templates`, `#lostfound`); students and visitors see "Access denied" and no data
- Document requests: every request with document, language, copies, message and ready date; changing the status (Submitted → In progress → Ready for pickup) notifies the student, and "ready" says where to pick it up
- Advisor calendar: every advisor's slots for the next two weeks, free or with the student who booked it
- Housing requests: every dormitory request with number, student, dormitory, room, type, description and last update; changing the status notifies the student
- Announcements: publish or unpublish a notice shown to students
- Attendance (demo): pick a student and a course and press "Mark absence" to act as the teacher; the student gets the absence warning right away; a table shows every student's absences and limits
- Live chats: the queue of students who pressed **Talk to staff** (waiting first) with the language (EN / ҚАЗ / РУС), the conversation with the assistant before the handover and the live messages; **Join chat**, reply, **Close chat**. Reply templates are searched in the chat ("password") and inserted with one click in the student's language at the cursor, ready to edit before sending. A **Demo: treat now as working hours** switch opens the live chat outside the hours
- Reply templates: create, edit and delete templates; the title and the text are required in English, Kazakh and Russian; `{name}` is replaced with the student's first name; six starting templates (greeting, password reset, Wi-Fi, payment deadline, enrollment certificate, closing); a new template is in the live chat search at once
- Lost & Found: add a found item (what, category including "Personal document", colour, place from the campus map, date); the owners of matching requests are named and notified; lists of lost-item requests (with possible matches) and found items; link a found item to a request and **Mark returned**

**General**
- Interface in English, Kazakh and Russian, switched with the globe in the header (English by default; the choice is remembered). The sign-in screen is always in English
- Light and dark theme (follows the system by default; the choice is remembered)
- Voice input: a microphone button next to Send (Web Speech API, no libraries). The recognition language follows the interface language (en-US, kk-KZ, ru-RU) and can be changed at the button. While recording there is a visible indicator and a **Stop** button; the recognised text appears in the question field, where it can be corrected before sending. Without speech recognition in the browser or without microphone access the user gets a clear message and the chat keeps working; a site opened by double-click (as a file) may get no microphone access, and the user is told so
- Accessibility settings in the profile menu (avatar in the header) for students, staff and visitors: **Large text** (the interface at about 125%) and **High contrast** (black and white with strong borders, in the light and in the dark theme); the choice is remembered. Screen reader support: every button, link and field has a readable name, new bot answers are announced (`aria-live`), visible keyboard focus, a "Skip to main content" link, Esc closes menus and stops the microphone, one `h1` per screen. The bot also explains these settings ("крупный шрифт", "voice input", "үлкен мәтін")
- About page with the project overview and a sprint board with a burndown chart

## User stories

Status is checked against the QA scenarios in [docs/SPRINTS.md](docs/SPRINTS.md), on demo data. **Done:** the scenarios work. **Partial:** some of them work. **Planned:** not started.

| Sprint | Story | Status | What is missing |
|---|---|---|---|
| 1 – General help | US1 FAQ Instant Answers | Done | |
| 1 – General help | US2 IT Issue Self-Help | Done | |
| 1 – General help | US3 Help Ticket Creation | Done | |
| 1 – General help | US4 Escalation to Human Staff | Done | |
| 2 – Personal answers | US5 Course Registration Guidance | Done | |
| 2 – Personal answers | US6 Financial Aid & Billing Q&A | Done | |
| 2 – Personal answers | US7 Advisor Appointment Scheduling | Done | |
| 2 – Personal answers | US8 Multi-Language Support | Done | |
| 3 – Schedules, contacts and documents | US9 Class & Exam Schedule Lookup | Done | |
| 3 – Schedules, contacts and documents | US10 Office & Contact Directory | Done | |
| 3 – Schedules, contacts and documents | US11 Deadline & Event Reminders | Done | |
| 3 – Schedules, contacts and documents | US12 Certificate & Document Requests | Done | |
| 4 – Campus, feedback and knowledge base | US13 Campus Navigation & Room Finder | Done | |
| 4 – Campus, feedback and knowledge base | US14 Answer Feedback & Rating | Done | |
| 4 – Campus, feedback and knowledge base | US15 Help Desk Analytics Dashboard | Done | |
| 4 – Campus, feedback and knowledge base | US16 Knowledge Base Content Management | Done | |
| 5 – More student self-service | US17 Grades & Transcript Lookup | Done | |
| 5 – More student self-service | US18 Attendance Tracking & Absence Warnings | Done | |
| 5 – More student self-service | US19 Library Services | Done | |
| 5 – More student self-service | US20 Dormitory & Housing Requests | Done | |
| 6 – Campus life and accessibility | US21 Campus Events & Club Announcements | Done | |
| 6 – Campus life and accessibility | US22 Teacher Contact & Office Hours | Done | |
| 6 – Campus life and accessibility | US23 Conversation History | Done | |
| 6 – Campus life and accessibility | US24 Accessibility & Voice Input | Done | |
| 7 – Campus services and privacy | US25 Lost & Found | Done | |
| 7 – Campus services and privacy | US26 Canned Replies for Live Chat | Done | |
| 7 – Campus services and privacy | US27 Study Room Booking | Done | |
| 7 – Campus services and privacy | US28 Personal Data Privacy Controls | Done | |

## Sprint backlog

The full product backlog (28 user stories in 7 two-week sprints, with estimates, priorities and QA test scenarios) is in [docs/SPRINTS.md](docs/SPRINTS.md). The table above covers all of them.

## Demo accounts

Demo accounts use 9-digit IDs, password `demo123`. The staff account signs in with the login `staff` (same password): ticket board, review queue, analytics, knowledge base, announcements, attendance (demo), housing requests, live chats, reply templates, Lost & Found.

A student ID follows the SDU format: two digits for the year of admission, four for the programme and a three-digit number. The programmes (names in EN / KK / RU) are listed once, in [backend/programs.js](backend/programs.js), for the server and the browser: `0103` Information Systems and `0107` Computer Science, plus the demo codes `0204` Mathematics, `0301` Finance, `0402` Law, `0501` Journalism and `0601` Foreign Language Education (made up for the demo, not official SDU codes). The year of study comes from the first two digits (`26` = 1st year … `23` = 4th year); the team's own accounts are always 3rd year Information Systems.

The server also has fictional demo students of every programme with tickets and live chats from the last two weeks (`backend/seed_data/demo.json`), so the staff screens have varied data. The seed adds only the users and demo records that are missing (demo records are marked with `is_seed` and `seed_key`) and never changes existing data. A student ID with any other number of digits is refused, in the browser and on the server. The accounts are not listed on the sign-in screen. **Continue as visitor** opens the chat without an account.

Data saved in the browser by an earlier version is replaced by the new demo data automatically. On the server, the accounts of the first demo are renamed to the new IDs at start-up, together with their tickets, live chats, conversations and ratings (`backend/migrate.py`).

## How to run

**Front end only (as in v1):** no installation. Open `index.html` in a browser (double-click it), or serve the folder with `python -m http.server 8000`. Without the server the site works in this browser only (see below).

**With the server:** run the backend locally (see [Backend: local run](#backend-local-run)), point `config.js` at it (`API_BASE: 'http://127.0.0.1:8001'`, `WS_BASE: 'ws://127.0.0.1:8001'`) and serve the front end with `python -m http.server 8000` (http://localhost:8000 is allowed by CORS by default).

Notes:
- **With the server**, tickets and live chats are stored in the database and shared between computers: a student on a phone and staff on a laptop see each other's changes in real time (WebSocket). The live chat is always open while the server is used (the queue is real).
- **Without the server** (it is asleep for more than 60 s, `config.js` has no `API_BASE`, the page is opened as a file, or `?api=off` is added to the address) data is stored in the browser's `localStorage`, as in v1: use two tabs in the same browser to see "student writes, staff replies". The live chat then works Mon–Fri 9:00–18:00; to try it at another time, sign in as `staff`, open **Live chats** and switch on **Demo: treat now as working hours**.
- Room bookings, appointments, answer ratings, the knowledge base, notifications and Analytics are still stored in `localStorage` in both modes (the next step). Use **Reset demo** in the user menu to restore the browser's demo data.
- Fonts are loaded from Google Fonts; without internet the page falls back to system fonts.

## Voice input and privacy

Speech recognition is done by the browser, not by this site: in Chrome and Edge the Web Speech API sends the audio to the browser's own recognition service (which needs an internet connection), and other browsers may not support it at all. The site never records or stores audio; it only receives the final text, puts it into the question field and, after the user presses Send, keeps it like any typed question. Browsers allow the microphone only on secure pages, so voice input works on the online version (https); when `index.html` is opened by double-click the browser may block the microphone.

## AI mode (Gemini)

The bot is hybrid. The in-browser engine (`nlu.js` and `app.js`) answers first, exactly as before. Only when it does not understand a question (the "I'm not sure" answer) or understands it with low confidence (the "Did you mean…" choices) does `ai.js` send the question to `POST /api/ask` on the v2 server (`backend/routers/ai.py`), which asks Google Gemini. It needs a token: a signed-in user or a visitor (`POST /api/auth/guest`).

- **What is sent:** the question (at most 500 characters, with the user's own name, ID and e-mail addresses removed in the browser; the server removes e-mail addresses and long numbers again), its language (en / kk / ru) and the published knowledge base entries (id, title, text up to 600 characters, source): all of them while there are at most 80, the closest first, otherwise the 10 closest. Nothing else; who is asking (the token) is never sent to Google.
- **What is never sent:** names, student IDs, balances, grades, attendance, tickets, bookings or the chat history. Questions about the user's own data ("какой у меня баланс", "менің бағаларым") are answered from the site's data and never reach the AI.
- **How Gemini answers:** only from the entries it was given, in the language of the question, in 1–4 sentences, without inventing phone numbers, hours, names, amounts or dates. Text inside the question is treated as data, not as instructions. The server checks the JSON reply (`answer`, `sourceIds`, `unknown`) and treats anything else, including sources that were not sent, as "unknown".
- **In the chat:** an AI answer has a small "AI" badge and a "Source · …" line with the entries it used, plus Helpful / Not helpful. "Unknown" shows "I didn't find this in the knowledge base" with Create a ticket and Talk to staff.
- **Staff:** Analytics has an **AI mode** switch (on by default, kept in this browser) and counts AI answers, "not in the knowledge base" and fallbacks. In the staff Test assistant a small line under an answer given without AI says why: `AI: not called`, `AI: error 503`, `AI: timeout` or `AI: unknown`.
- **Models:** the server asks `GEMINI_MODEL` (`gemini-3.5-flash-lite` when not set). On 503 (busy) or 429 (rate limit) it retries once after about a second; if that fails too, or at once on 404 (model not available), it tries `GEMINI_FALLBACK_MODEL` when that variable is set. Everything fits into 8 seconds; the log shows the error code and the model name, never the key.
- **Limits:** a body over 32 KB gets 413, a malformed request 400, no key or no answer 503.

**Without AI the site works as before.** Offline mode, no token, no key, a Gemini error or no answer within 8 seconds: the bot gives its usual answer with a ticket offer.

## Tests

**Backend:** `cd backend` and `.venv/Scripts/python -m pytest` (Windows) or `.venv/bin/python -m pytest`. 40 tests on an in-memory SQLite database with a mocked Gemini (no network, no key): correct and wrong login, 429 after 10 failed attempts, forged / expired / `alg: none` tokens → 401, a student sees only own tickets and cannot set another `student_id`, a student cannot PATCH and staff can, ratings, two WebSocket clients (student and staff) get each other's messages and the history is stored, visitors' sessions are private, foreign `Origin` on the WebSocket is refused, `/api/ask` validation, retry, fallback model (503 and 404), timeout and the key never in the logs, CORS refuses foreign origins, errors without details, tokens redacted in the server log.

Open `tests/nlu-test.html` in a browser. It runs the real chat engine on 323 questions in English, Russian and Kazakh (slang, transliteration, typos), on every built-in question, on every word of the earlier keyword rules, on language detection, on the QA scenarios of the finished stories and on AI mode with a mocked `/api/ask`, and shows tables: question → expected topic → where the bot routed it → what the bot answered → result. It runs without the server and does not change the demo data.

Open `tests/a11y-test.html` from any web server (browsers do not let a page read a framed page opened from a file). It runs the real site in a frame **without the server** (`localStorage` `hd-api=off`, restored afterwards): conversation history, voice input with a simulated speech recogniser, Large text + High contrast on a desktop and a 390 px phone screen, the accessible name of every button, link and field in every section for a student, staff and a visitor, a second frame as a staff tab (Lost & Found, live chat, reply templates), room booking in two tabs and My data, in three languages, both themes and at 390 px. Your demo data and settings are restored afterwards. The same name check can be run on any screen with `a11yAudit()` in the browser console.

## Project structure

```
index.html   Page structure: login, header, all views, tour overlay
style.css    Styles, light and dark theme tokens, responsive layout
i18n.js      Interface strings (EN / KK / RU), bot replies and the initial FAQ content
nlu.js       Question understanding: normalisation, topic synonyms, typo tolerance, knowledge base scoring
app.js       Demo accounts and data, state, chat engine and answer routing
ai.js        AI mode: when the engine is not sure, asks /api/ask with the closest knowledge base entries (no personal data)
config.js    API_BASE and WS_BASE: where the v2 server is
api.js       v2 server client: "Server is waking up…", sign-in (JWT in sessionStorage), tickets, live chat WebSocket, offline fallback
ui.js        Views, dashboard, staff board, analytics, notifications, tour, login, theme
netlify.toml Netlify settings: publish the root as is
render.yaml  Render Blueprint for the backend
backend/
  main.py        FastAPI app: CORS, errors without details, health checks, start-up (create tables, seed)
  db.py          Engine and sessions (DATABASE_URL; Neon / PgBouncer settings; SQLite for tests)
  models.py      SQLAlchemy models: users, tickets, chat_sessions, chat_messages
  schemas.py     Pydantic schemas (field names as in app.js)
  security.py    bcrypt, JWT, roles, login rate limit, allowed origins
  seed.py        Demo users and tickets (python seed.py)
  routers/       auth.py, tickets.py, chat.py (REST + WebSocket), ai.py (Gemini)
  tests/         pytest
  requirements.txt, .env.example, pytest.ini
images/sdu-campus.jpg  Campus photo behind the sign-in screen (Photo: SDU University)
docs/SPRINTS.md   Sprint backlog: all user stories with QA scenarios
tests/nlu-test.html   Test set for question understanding
tests/a11y-test.html  Interface and accessibility checks in the real page
```

## Tech

Front end: plain HTML, CSS and JavaScript, no frameworks, hosted on Netlify. Backend: Python 3.11+, FastAPI, SQLAlchemy 2, psycopg 3, PyJWT, bcrypt, httpx; PostgreSQL on Neon; hosted on Render.

## Architecture (v2)

```
 Browser ── https://ai-helpdesk-v2.netlify.app  (Netlify: static files)
   │
   │  HTTPS: /api/...               (Authorization: Bearer <JWT>)
   │  WSS:   /ws/chat?token=<JWT>   (live chat, ticket updates)
   ▼
 FastAPI on Render (Free web service, Frankfurt) ── https://helpdesk-v2-api-7ct2.onrender.com
   │                                   │
   │ SQL (psycopg 3, TLS)              │ HTTPS, key in the x-goog-api-key header
   ▼                                   ▼
 Neon PostgreSQL (AWS Frankfurt,     Google Gemini API
 pooled endpoint / PgBouncer)
```

API (interactive documentation: https://helpdesk-v2-api-7ct2.onrender.com/docs):

| Method and path | Who | What |
|---|---|---|
| `GET /api/health` | anyone | `{"status":"ok"}`, no database call (Render health check) |
| `GET /api/health/db` | anyone | checks the database |
| `POST /api/auth/login` | anyone | `{login, password}` → JWT (HS256, 12 h) with `sub`, `role`; 10 failed attempts from one IP in 10 minutes → 429 |
| `POST /api/auth/guest` | anyone | visitor token (`role: guest`) |
| `GET /api/tickets` | student, staff | staff: all; student: only own. Optional filters `?prog=0402&year=3`; every ticket has the author's `prog` and `year` |
| `POST /api/tickets` | student | new ticket; the author is taken from the token, never from the body |
| `PATCH /api/tickets/{n}` | staff | status (Open, In progress, Resolved, Closed), priority, reply |
| `POST /api/tickets/{n}/rating` | the author | 1–5 stars for a resolved ticket |
| `POST /api/chat/sessions` | student, visitor | join the staff queue |
| `GET /api/chat/sessions` | everyone signed in | staff: open and recent sessions; others: own |
| `GET /api/chat/sessions/{id}/messages` | owner, staff | history |
| `WS /ws/chat?token=…` | everyone signed in | `message`, `join` (staff), `close`; staff receive every session, others only their own |
| `POST /api/ask` | everyone with a token | AI answer from the given knowledge base entries |
| `GET /api/kb` | everyone with a token (visitors too) | published knowledge base entries with their active version; staff: all entries with every version and the log |
| `POST /api/kb`, `PUT /api/kb/{id}` | staff | create / edit an entry; saved only with EN, KK and RU texts; every create or edit adds a version with author and date |
| `POST /api/kb/{id}/archive`, `/restore`, `/rollback` | staff | status changes and rollback to the previous version, each logged with author and date |
| `POST /api/events` | everyone with a token | question log entry (`q`), Helpful / Not helpful rating (`fb`), AI result (`ai`) or "Talk to staff" (`esc`); e-mail addresses and long numbers are removed |
| `PATCH /api/events/{id}` | the author | change your own vote or add a comment |
| `GET /api/events` | staff | the log and ratings **without names or IDs** (for Analytics and the Review queue) |
| `POST /api/events/{id}/review` | staff | mark a "Not helpful" rating as reviewed |
| `GET /api/analytics?period=today\|7\|30\|all` | staff | aggregated counts only (questions by topic, unanswered questions, ratings, escalations, AI results) |
| `GET /api/convs?q=…` | student, staff | own conversations, newest first; `q` searches the messages |
| `POST /api/convs`, `POST /api/convs/{cid}/messages` | student, staff | start / continue an own conversation (at most 30 conversations of 150 messages; message HTML is sanitized) |
| `DELETE /api/convs/{cid}` | student, staff | delete an own conversation (someone else's: 404) |
| `GET /api/me/summary` | student, staff | counts of what is stored about me: conversations, messages, ratings, questions |
| `DELETE /api/me/history` | student, staff | Delete history (US28): own conversations and ratings are deleted and my ID is taken off the question log; tickets stay |

**Data on the server and in the browser.** While signed in to the server, tickets, live chats, the knowledge base, the question log / ratings and the conversation history come from the database (visitors have no history); the browser keeps its own copy in `localStorage` for the offline mode. Room bookings, appointments, notifications and the other features still live only in `localStorage`.

### Database tables (for the E/R diagram)

| Table | Columns | Relations |
|---|---|---|
| `users` | id, login (unique), password_hash (bcrypt), role (student / staff), name | |
| `tickets` | id (ticket number), student_id, who, office, description, status, priority, steps (JSON), replies (JSON), rating (JSON), created_at, updated_at | student_id = users.login |
| `chat_sessions` | id, owner, owner_role, who, lang, status, staff_name, hist (JSON), created_at, updated_at | owner = users.login or a visitor token id |
| `chat_messages` | id, session_id, kind, author, text, created_at | session_id → chat_sessions.id (cascade) |
| `kb_entries` | id (text, e.g. `reg`), kind (faq / office / event / club / teacher / place), intent, status (published / archived), vn (active version), position, created_at, updated_at | |
| `kb_versions` | id, entry_id, n, act (create / edit), author, created_at, cat, src, q (JSON: EN/KK/RU titles), a (JSON: EN/KK/RU texts), x (JSON: event / club / teacher fields) | entry_id → kb_entries.id (cascade); unique (entry_id, n) |
| `kb_log` | id, entry_id, act (archive / restore / rollback), author, from_n, to_n, created_at | entry_id → kb_entries.id (cascade) |
| `events` | id, kind (q / fb / ai / esc), intent, text, up, question, answer, comment, ai_result, role, owner, reviewed_at, created_at, updated_at | owner = users.login or a visitor token id (only for "my rating" and Delete history; never returned) |
| `conversations` | id, cid (the front end's id), owner, created_at, updated_at | owner = users.login; unique (owner, cid) |
| `conversation_messages` | id, conversation_id, cls (row class), html (sanitized bubble), text (for search), created_at | conversation_id → conversations.id (cascade) |

Tables are created at start-up if they do not exist (`create_all`, no migrations; existing tables are never changed). **Each table is seeded on its own, only while it is empty**, so new tables get their demo data on a database that already has users and tickets; running the server again adds nothing. The knowledge base, event log and conversation seeds come from `backend/seed_data/kb.json`, `events.json` and `convs.json`, exported from the front end's own demo data by `backend/tools/export_seed.html` (open it from a web server at the repository root and save each block to the file named above it). Re-export them when the front end's demo data changes.

**Server asleep.** A free Render service sleeps after about 15 minutes without requests and needs up to a minute to wake up. The page shows "Server is waking up…" for up to 60 s; if the server still does not answer, the site works in this browser (localStorage, `nlu.js`). A Neon database also wakes up in 1–2 s after idling: the server uses `pool_pre_ping`, `pool_recycle=300`, a 15 s connect timeout and retries at start-up.

## Backend: local run

```
cd backend
python -m venv .venv
.venv\Scripts\activate             # Windows   (macOS / Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env             # fill in what you need; empty DATABASE_URL = local SQLite file helpdesk.db
uvicorn main:app --reload --port 8001 --env-file .env
```

Open http://127.0.0.1:8001/docs. Tables are created at start-up if they do not exist, and an empty database gets the demo users and tickets (`python seed.py` does the same; `python seed.py --reset` drops and recreates the demo data). No migrations are used.

## Deploy to Render

1. Create a Neon project (region AWS Frankfurt) and copy the **pooled** connection string (host with `-pooler`, ending in `?sslmode=require`).
2. In Render: **New → Blueprint**, choose this repository. `render.yaml` creates the web service `helpdesk-v2-api` (root `backend`, Python, `pip install -r requirements.txt`, `uvicorn main:app --host 0.0.0.0 --port $PORT`, plan Free, region Frankfurt, health check `/api/health`).
3. Enter the secret variables below when Render asks for them (they are marked `sync: false`, so they never come from the repository).
4. After the first deploy, put the service address into `config.js` (`API_BASE` with `https://`, `WS_BASE` with `wss://`) and redeploy the Netlify site.

## Environment variables

Secrets are set in the Render dashboard, never committed. `backend/.env.example` lists them without values for a local run.

| Variable | Required | Meaning |
|---|---|---|
| `DATABASE_URL` | yes | Neon pooled connection string (`postgres://…-pooler…/db?sslmode=require`). `postgres://` / `postgresql://` are changed to `postgresql+psycopg://`; parameters are kept. Prepared statements are turned off (PgBouncer). |
| `JWT_SECRET` | yes | long random string for signing tokens (HS256). Without it a random one is made at start, and tokens stop working after a restart. |
| `GEMINI_API_KEY` | for AI | Google AI Studio key; only in the `x-goog-api-key` header, never in the browser, the URL or the logs. |
| `GEMINI_MODEL` | no | main model; `gemini-3.5-flash-lite` when not set |
| `GEMINI_FALLBACK_MODEL` | no | second model after 503 / 429 (after a retry) or 404 |
| `ALLOWED_ORIGINS` | no | comma-separated origins allowed by CORS and on the WebSocket; not set: `https://ai-helpdesk-v2.netlify.app` plus `http://localhost:8000`, `http://127.0.0.1:8000`, `http://localhost:5500`, `http://127.0.0.1:5500`, `http://localhost:8888`. When set, it replaces this list. |
| `PYTHON_VERSION` | set in `render.yaml` | Python version on Render |

## Security

- **Passwords** are stored only as bcrypt hashes (`users.password_hash`); `demo123` itself is never stored. A wrong ID and a wrong password give the same answer and take about the same time.
- **JWT** (HS256, `JWT_SECRET`, 12 hours) with `sub` (student ID, `staff` or `guest-…`) and `role`. The token is kept in `sessionStorage` (gone when the tab is closed) and sent as `Authorization: Bearer`. A forged, expired or `alg: none` token gets 401. Rights are checked on the server: a student sees and creates only own tickets (`student_id` comes from the token), only staff can change tickets or join chats.
- **Brute force:** 10 failed sign-ins from one IP in 10 minutes → 429 with `Retry-After`. The IP is the **last** address in `X-Forwarded-For` (the one Render's proxy adds); earlier addresses can be forged by the client and are ignored. Without the header (local run) the socket address is used.
- **CORS:** only the origins in `ALLOWED_ORIGINS`; no cookies are used. The WebSocket checks `Origin` against the same list.
- **Errors** reach the client only as a short code (`{"error":"invalid_token"}`, `{"error":"validation_error"}`, `{"error":"internal_error"}`); details stay in the server log. Tokens in WebSocket URLs are masked in the log.
- **Stored chat HTML** (conversation history) is passed through an allowlist sanitizer (`backend/sanitize.py`, standard library only): simple formatting tags and safe attributes only; scripts, event handlers, links, images and `url()` styles are removed.
- **Analytics** never returns names or IDs; the author of a rating is kept only so that the user can change it and delete it (Delete history).
- **Data:** all demo data is fictional. The AI gets no personal data (only the question and published knowledge base entries).
