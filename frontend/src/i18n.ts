import { extensionWords } from "./extensionWords";
import { memberWords } from "./memberWords";
import { portalWords } from "./portalWords";
import { privacyWords } from "./privacyWords";
import i18n from "i18next";
import { initReactI18next } from "react-i18next";
const words: Record<string, [string, string]> = {
  ...portalWords,
  ...memberWords,
  ...extensionWords,
  ...privacyWords,
  "Service needs review": ["सेवा की जाँच आवश्यक है", "सेवा तपासणे आवश्यक आहे"],
  "Choose a service above to help route your report. If you submit without one, a reviewer will need to ask for clarification and your details will stay hidden.":
    [
      "सही विभाग तक शिकायत पहुँचाने के लिए ऊपर सेवा चुनें। बिना सेवा चुने भेजने पर समीक्षक को स्पष्टीकरण माँगना होगा और आपके विवरण छिपे रहेंगे।",
      "योग्य विभागाकडे तक्रार पाठवण्यासाठी वर सेवा निवडा. सेवा न निवडता तक्रार पाठवल्यास तपास अधिकाऱ्याला स्पष्टीकरण मागावे लागेल आणि तुमचे तपशील लपवले जातील.",
    ],
  "Confirm service": ["सेवा की पुष्टि करें", "सेवेची पुष्टी करा"],
  "The service was unclear when you submitted this report. Confirm only if the service is correct and the report is safe to share with staff, including its location and attachments.":
    [
      "शिकायत दर्ज करते समय सेवा स्पष्ट नहीं थी। सेवा सही हो और स्थान व संलग्न फ़ाइलों सहित शिकायत कर्मचारियों से साझा करना सुरक्षित हो तभी पुष्टि करें।",
      "तक्रार नोंदवताना सेवा स्पष्ट नव्हती. सेवा योग्य असेल आणि ठिकाण व जोडलेल्या फाइल्ससह तक्रार कर्मचाऱ्यांना दाखवणे सुरक्षित असेल तरच पुष्टी करा.",
    ],
  "Confirm and retry assignment": [
    "पुष्टि करके फिर से आवंटन का प्रयास करें",
    "पुष्टी करून वाटपासाठी पुन्हा पाठवा",
  ],
  "Check your report before registration": [
    "दर्ज करने से पहले जाँचें",
    "नोंदणीपूर्वी तपासा",
  ],
  "People affected": ["प्रभावित लोग", "बाधित नागरिक"],
  Urgent: ["तुरंत", "तातडीचे"],
  "Protected report": ["गोपनीय शिकायत", "गोपनीय तक्रार"],
  "Routine reports may use masked text for external similarity search after confirmation.":
    [
      "पुष्टि के बाद सामान्य शिकायतों के छिपाए गए विवरण से बाहरी समानता खोज हो सकती है।",
      "पुष्टीनंतर सामान्य तक्रारीतील ओळख लपवलेला मजकूर बाह्य साम्य शोधासाठी वापरला जाऊ शकतो.",
    ],
  Service: ["सेवा", "सेवा"],
  Taluka: ["तालुका", "तालुका"],
  "Confirm and register": ["पुष्टि करके दर्ज करें", "पुष्टी करून नोंदवा"],
  "Review draft": ["मसौदा जाँचें", "मसुदा तपासा"],
  "sla warning": ["समय सीमा से पहले चेतावनी", "मुदतीपूर्वी सूचना"],
  "resolution proposed": ["समाधान प्रस्तावित", "उपाय सुचवला"],
  "Your voice,": ["आपकी आवाज़,", "तुमचा आवाज,"],
  "your city.": ["आपका शहर।", "तुमचे शहर."],
  "Report local issues and follow every step toward resolution.": [
    "स्थानीय समस्या दर्ज करें और समाधान की प्रगति देखें।",
    "स्थानिक समस्या नोंदवा आणि निराकरणाची प्रगती पहा.",
  ],
  "Welcome back": ["फिर से स्वागत है", "पुन्हा स्वागत आहे"],
  "Sign in to your CivicAI account.": [
    "अपने CivicAI खाते में प्रवेश करें।",
    "तुमच्या CivicAI खात्यात प्रवेश करा.",
  ],
  "Email address": ["ईमेल पता", "ईमेल पत्ता"],
  Password: ["पासवर्ड", "पासवर्ड"],
  "Sign in": ["प्रवेश करें", "प्रवेश करा"],
  "Create account": ["खाता बनाएं", "खाते तयार करा"],
  "New here?": ["नए हैं?", "नवीन आहात?"],
  "Already registered?": ["पहले से पंजीकृत?", "आधीच नोंदणी केली आहे?"],
  "Sign out": ["बाहर निकलें", "बाहेर पडा"],
  "My reports": ["मेरी शिकायतें", "माझ्या तक्रारी"],
  "New report": ["नई शिकायत", "नवीन तक्रार"],
  "Work queue": ["कार्य सूची", "कार्य सूची"],
  Notifications: ["सूचनाएँ", "सूचना"],
  Reviews: ["समीक्षा", "पुनरावलोकन"],
  Administration: ["प्रशासन", "प्रशासन"],
  "Describe the issue": ["समस्या का विवरण", "समस्येचे वर्णन"],
  "What happened? Include a nearby landmark if relevant.": [
    "क्या हुआ? पास के स्थान का नाम लिखें।",
    "काय झाले? जवळची खूण लिहा.",
  ],
  "Submit report": ["शिकायत दर्ज करें", "तक्रार नोंदवा"],
  "Restricted handling": ["गोपनीय शिकायत", "गोपनीय तक्रार"],
  "Record voice": ["आवाज़ रिकॉर्ड करें", "आवाज रेकॉर्ड करा"],
  "Add photos": ["फोटो जोड़ें", "फोटो जोडा"],
  "Add location": ["स्थान जोड़ें", "ठिकाण जोडा"],
  "Use my location": ["मेरा स्थान", "माझे ठिकाण"],
  "Confirm pin": ["स्थान की पुष्टि", "ठिकाण निश्चित करा"],
  Timeline: ["घटनाक्रम", "घटनाक्रम"],
  "No reports yet": ["अभी कोई शिकायत नहीं", "अद्याप तक्रार नाही"],
  "All statuses": ["सभी स्थितियाँ", "सर्व स्थिती"],
  "No updates yet": ["अभी कोई सूचना नहीं", "अद्याप सूचना नाही"],
  "Loading…": ["लोड हो रहा है…", "लोड होत आहे…"],
  "Confirm transcript": ["विवरण की पुष्टि करें", "मजकूर तपासला"],
  Back: ["वापस", "मागे"],
  "Remove recording": ["रिकॉर्डिंग हटाएँ", "रेकॉर्डिंग काढा"],
  "Evidence and location": ["सबूत और स्थान", "पुरावे व ठिकाण"],
  "Attach this recording to my report": [
    "मेरी शिकायत में यह रिकॉर्डिंग जोड़ें",
    "माझ्या तक्रारीला हे रेकॉर्डिंग जोडा",
  ],
  "For sensitive issues. Only cleared staff can handle the case. External voice transcription is disabled.":
    [
      "संवेदनशील मामलों के लिए। केवल अधिकृत कर्मचारी इसे देख सकते हैं। आवाज़ को लिखने के लिए बाहर नहीं भेजा जाएगा।",
      "संवेदनशील प्रकरणांसाठी. केवळ अधिकृत कर्मचारी हे प्रकरण हाताळू शकतात. आवाज बाहेरील सेवेला पाठवला जाणार नाही.",
    ],
  "Allow an external speech service to convert this demo recording to text.": [
    "इस डेमो रिकॉर्डिंग को लिखित रूप में बदलने के लिए बाहरी सेवा को भेजने की अनुमति दें।",
    "हे डेमो रेकॉर्डिंग मजकुरात बदलण्यासाठी बाहेरील सेवेला पाठवण्यास परवानगी द्या.",
  ],
  "Transcribe recording": [
    "आवाज़ को लिखित रूप में बदलें",
    "रेकॉर्डिंगचे मजकुरात रूपांतर करा",
  ],
  "Preview only. Audio uploads when you transcribe or submit for review.": [
    "अभी सिर्फ़ पूर्वावलोकन। आवाज़ को लिखित रूप में बदलने या शिकायत भेजने पर अपलोड होगा।",
    "सध्या फक्त पूर्वावलोकन. मजकुरात रूपांतर करताना किंवा तक्रार पाठवताना आवाज अपलोड होईल.",
  ],
  "Choose the incident location on the map or use your device. Check the pin before confirming.":
    [
      "नक्शे पर घटना का स्थान चुनें या अपना स्थान लें। पुष्टि से पहले पिन जाँचें।",
      "नकाशावर घटनेचे ठिकाण निवडा किंवा तुमचे स्थान वापरा. पुष्टीपूर्वी पिन तपासा.",
    ],
  "Cancel location search": ["स्थान खोजना रोकें", "ठिकाण शोधणे थांबवा"],
  "Synthetic demo only. Do not enter personal information.": [
    "केवल डेमो। निजी जानकारी न दें।",
    "फक्त डेमो. वैयक्तिक माहिती देऊ नका.",
  ],
  "Report registered": ["शिकायत दर्ज हुई", "तक्रार नोंदली"],
  submitted: ["दर्ज हुई", "नोंद झाली"],
  triage: ["जाँच जारी", "तपासणी सुरू"],
  "awaiting clarification": ["जानकारी आवश्यक", "माहिती आवश्यक"],
  assigned: ["सौंपी गई", "सोपवली"],
  "in progress": ["काम जारी", "काम सुरू"],
  "under review": ["समीक्षा जारी", "पुनरावलोकन सुरू"],
  resolved: ["समाधान हुआ", "निराकरण झाले"],
  closed: ["बंद", "बंद"],
  reopened: ["फिर से खुली", "पुन्हा उघडली"],
  "manual required": ["मानवीय जाँच आवश्यक", "कर्मचारी तपासणी आवश्यक"],
  queued: ["कतार में", "रांगेत"],
  succeeded: ["सफल", "यशस्वी"],
  running: ["प्रक्रिया जारी", "प्रक्रिया सुरू"],
  "waiting for review": ["समीक्षा की प्रतीक्षा", "पुनरावलोकन बाकी"],
  "waiting for input": ["उत्तर की प्रतीक्षा", "उत्तराची प्रतीक्षा"],
  Actions: ["कार्रवाई", "कृती"],
  reply: ["उत्तर दें", "उत्तर द्या"],
  Rating: ["रेटिंग", "गुणांकन"],
  "Select a rating": ["रेटिंग चुनें", "गुण निवडा"],
  "Use Feedback to save your rating separately from closing the case.": [
    "रेटिंग सहेजने के लिए प्रतिक्रिया दबाएँ। शिकायत बंद करना एक अलग कदम है।",
    "गुण नोंदवण्यासाठी अभिप्राय निवडा. तक्रार बंद करणे ही वेगळी कृती आहे.",
  ],
  "Closed cases rated 4 or 5 may help future reviewers. Only service labels and selected issue terms may be sent for embedding.":
    [
      "4 या 5 अंक वाली बंद शिकायतें भविष्य की समीक्षा में मदद कर सकती हैं। खोज के लिए केवल सेवा का नाम और समस्या के चुने हुए शब्द भेजे जा सकते हैं।",
      "4 किंवा 5 गुण मिळालेल्या बंद तक्रारी पुढील तपासणीसाठी वापरल्या जाऊ शकतात. शोधासाठी फक्त सेवेचे नाव आणि समस्येचे निवडक शब्द पाठवले जाऊ शकतात.",
    ],
  feedback: ["प्रतिक्रिया", "अभिप्राय"],
  close: ["बंद करें", "बंद करा"],
  reopen: ["फिर से खोलें", "पुन्हा उघडा"],
  "Nearby landmark": ["पास की निशानी", "जवळची खूण"],
  "Asset number, if known": [
    "संपत्ति संख्या, यदि पता हो",
    "मालमत्ता क्रमांक, माहीत असल्यास",
  ],
  "Note or resolution details": [
    "टिप्पणी या समाधान का विवरण",
    "नोंद किंवा उपायाचा तपशील",
  ],
  Stop: ["रोकें", "थांबा"],
  Next: ["आगे", "पुढे"],
  Previous: ["पीछे", "मागे"],
};
const resource = (i: 0 | 1) => ({
  translation: Object.fromEntries(
    Object.entries(words).map(([k, v]) => [k, v[i]]),
  ),
});
i18n.use(initReactI18next).init({
  resources: { en: { translation: {} }, hi: resource(0), mr: resource(1) },
  lng: localStorage.getItem("locale") || "en",
  fallbackLng: "en",
  keySeparator: false,
  interpolation: { escapeValue: false },
});
document.documentElement.lang = i18n.language;
i18n.on("languageChanged", (lang) => {
  localStorage.setItem("locale", lang);
  document.documentElement.lang = lang;
});
