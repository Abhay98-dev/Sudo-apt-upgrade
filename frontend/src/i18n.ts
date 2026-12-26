import i18n from "i18next";
import { initReactI18next } from "react-i18next";
const words: Record<string, [string, string]> = {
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
  "I agree to send this synthetic recording for transcription.": [
    "मैं प्रतिलेखन के लिए यह कृत्रिम रिकॉर्डिंग भेजने को सहमत हूँ।",
    "मी लिप्यंतरणासाठी हे कृत्रिम रेकॉर्डिंग पाठवण्यास सहमत आहे.",
  ],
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
