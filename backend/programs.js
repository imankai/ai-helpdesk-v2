/* Programmes of study and the student ID rule. ONE list for both sides:
     front end   <script src="backend/programs.js"> (Netlify publishes the whole repository) -> window.HD_PROGRAMS
     server      backend/programs.py reads the JSON object assigned below (up to the last "}" of this file)
   so everything between the outer braces must stay strict JSON (double quotes, no comments, no trailing commas).

   Student ID (9 digits): 2 digits year of admission ("years": 26 = 1st year, 25 = 2nd, 24 = 3rd, 23 = 4th),
   4 digits programme ("programs"), 3 digits number. Fictional demo students are numbered 9xx.
   "programs": 0103 Information Systems and 0107 Computer Science are the codes SDU uses in student IDs.
   0204, 0301, 0402, 0501 and 0601 are DEMO codes made up for this project, NOT official SDU codes ("demo": true).
   "fixed": the four team accounts use real student IDs; the rule does not apply to them: they are all
   3rd year Information Systems, whatever the first digits say. */
window.HD_PROGRAMS = {
  "years": {"26": 1, "25": 2, "24": 3, "23": 4},
  "programs": {
    "0103": {"en": "Information Systems", "kk": "Ақпараттық жүйелер", "ru": "Информационные системы", "demo": false},
    "0107": {"en": "Computer Science", "kk": "Компьютерлік ғылымдар", "ru": "Компьютерные науки", "demo": false},
    "0204": {"en": "Mathematics", "kk": "Математика", "ru": "Математика", "demo": true},
    "0301": {"en": "Finance", "kk": "Қаржы", "ru": "Финансы", "demo": true},
    "0402": {"en": "Law", "kk": "Құқықтану", "ru": "Юриспруденция", "demo": true},
    "0501": {"en": "Journalism", "kk": "Журналистика", "ru": "Журналистика", "demo": true},
    "0601": {"en": "Foreign Language Education", "kk": "Шетел тілі педагогикасы", "ru": "Педагогика иностранного языка", "demo": true}
  },
  "fixed": {
    "240103028": {"prog": "0103", "year": 3},
    "240103004": {"prog": "0103", "year": 3},
    "250103176": {"prog": "0103", "year": 3},
    "240103009": {"prog": "0103", "year": 3}
  }
};
