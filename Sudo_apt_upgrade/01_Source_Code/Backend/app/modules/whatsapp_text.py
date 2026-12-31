"""Wording for the WhatsApp helpdesk in English, Hindi and Marathi.

Every entry is (en, hi, mr). Command words stay in Latin capitals in all three languages so a
citizen can copy them from any reply.
"""

LANGS = ("en", "hi", "mr")

TEXT = {
    "menu": (
        (
            "CivicAI · Nanded grievance helpdesk\n\n"
            "To report a problem, just describe it here. You can also send a photo, a voice note, "
            "or your location.\n\n"
            "Commands:\n"
            "STATUS – your reports\n"
            "GRV-… – status of one report\n"
            "CATEGORIES – issue types\n"
            "LANGUAGE: English / हिंदी / मराठी\n"
            "PRIVACY – how your data is used\n"
            "CANCEL – discard the current draft\n"
            "STOP – stop updates here"
        ),
        (
            "CivicAI · नांदेड शिकायत सहायता\n\n"
            "समस्या दर्ज करने के लिए उसे यहीं लिखकर भेजें. आप फोटो, वॉइस नोट या अपनी लोकेशन भी "
            "भेज सकते हैं.\n\n"
            "कमांड:\n"
            "STATUS – आपकी शिकायतें\n"
            "GRV-… – किसी एक शिकायत की स्थिति\n"
            "CATEGORIES – समस्या के प्रकार\n"
            "भाषा: English / हिंदी / मराठी\n"
            "PRIVACY – आपके डेटा का उपयोग\n"
            "CANCEL – मौजूदा ड्राफ्ट हटाएँ\n"
            "STOP – यहाँ अपडेट बंद करें"
        ),
        (
            "CivicAI · नांदेड तक्रार मदत केंद्र\n\n"
            "तक्रार नोंदवण्यासाठी समस्या इथेच लिहून पाठवा. तुम्ही फोटो, व्हॉइस नोट किंवा तुमचे "
            "लोकेशनही पाठवू शकता.\n\n"
            "आज्ञा:\n"
            "STATUS – तुमच्या तक्रारी\n"
            "GRV-… – एका तक्रारीची स्थिती\n"
            "CATEGORIES – समस्यांचे प्रकार\n"
            "भाषा: English / हिंदी / मराठी\n"
            "PRIVACY – तुमच्या माहितीचा वापर\n"
            "CANCEL – सध्याचा मसुदा रद्द करा\n"
            "STOP – इथे अपडेट बंद करा"
        ),
    ),
    "draft_hint": (
        "You have a report in progress. Send more details to continue, or CANCEL to discard it.",
        "आपकी एक शिकायत अधूरी है. जारी रखने के लिए और जानकारी भेजें, या हटाने के लिए CANCEL भेजें.",
        "तुमची एक तक्रार अपूर्ण आहे. पुढे जाण्यासाठी अधिक माहिती पाठवा, किंवा रद्द करण्यासाठी CANCEL पाठवा.",
    ),
    "cancelled": (
        "Draft discarded. Describe a problem any time to start a new report.",
        "ड्राफ्ट हटा दिया गया. नई शिकायत के लिए कभी भी समस्या लिखकर भेजें.",
        "मसुदा रद्द केला. नवीन तक्रारीसाठी कधीही समस्या लिहून पाठवा.",
    ),
    "stopped": (
        (
            "You will no longer receive updates here. Send START to turn them back on. "
            "You can still check with STATUS."
        ),
        (
            "अब आपको यहाँ अपडेट नहीं भेजे जाएँगे. दोबारा शुरू करने के लिए START भेजें. "
            "STATUS भेजकर आप कभी भी स्थिति देख सकते हैं."
        ),
        (
            "आता तुम्हाला इथे अपडेट पाठवले जाणार नाहीत. पुन्हा सुरू करण्यासाठी START पाठवा. "
            "STATUS पाठवून तुम्ही कधीही स्थिती पाहू शकता."
        ),
    ),
    "started": (
        "Updates are on again.",
        "अपडेट फिर से चालू हैं.",
        "अपडेट पुन्हा सुरू झाले आहेत.",
    ),
    "lang_set": (
        "Language set to English.",
        "भाषा हिंदी कर दी गई है.",
        "भाषा मराठी केली आहे.",
    ),
    "privacy": (
        (
            "Your privacy:\n"
            "• This is an automated helpdesk. Your messages are processed, including by an AI "
            "service, to register and route your report.\n"
            "• Your number is used only to send updates in this chat.\n"
            "• Sensitive reports are kept private and are never sent to an external AI service.\n"
            "• Voice notes are transcribed only after you agree.\n"
            "• Send STOP to stop updates, or DELETE MY DATA to unlink this number and erase "
            "unsent drafts.\n"
            "For other requests, contact your district grievance office."
        ),
        (
            "आपकी गोपनीयता:\n"
            "• यह एक स्वचालित हेल्पडेस्क है. आपकी शिकायत दर्ज करने और सही विभाग तक पहुँचाने के लिए "
            "आपके संदेशों का उपयोग होता है, जिसमें एक AI सेवा भी शामिल है.\n"
            "• आपका नंबर केवल इसी चैट में अपडेट भेजने के लिए उपयोग होता है.\n"
            "• संवेदनशील शिकायतें गोपनीय रखी जाती हैं और किसी बाहरी AI सेवा को नहीं भेजी जातीं.\n"
            "• वॉइस नोट आपकी सहमति के बाद ही लिखित रूप में बदले जाते हैं.\n"
            "• अपडेट बंद करने के लिए STOP भेजें, या इस नंबर को अलग करने और अधूरे ड्राफ्ट मिटाने के "
            "लिए DELETE MY DATA भेजें.\n"
            "अन्य अनुरोधों के लिए अपने जिला शिकायत कार्यालय से संपर्क करें."
        ),
        (
            "तुमची गोपनीयता:\n"
            "• ही एक स्वयंचलित मदत सेवा आहे. तुमची तक्रार नोंदवण्यासाठी आणि योग्य विभागाकडे "
            "पाठवण्यासाठी तुमच्या संदेशांचा वापर होतो, यात एका AI सेवेचाही समावेश आहे.\n"
            "• तुमचा नंबर फक्त याच चॅटमध्ये अपडेट पाठवण्यासाठी वापरला जातो.\n"
            "• संवेदनशील तक्रारी गोपनीय ठेवल्या जातात आणि कोणत्याही बाहेरील AI सेवेकडे पाठवल्या "
            "जात नाहीत.\n"
            "• व्हॉइस नोट तुमच्या संमतीनंतरच लिखित स्वरूपात बदलले जातात.\n"
            "• अपडेट बंद करण्यासाठी STOP पाठवा, किंवा हा नंबर वेगळा करण्यासाठी आणि अपूर्ण मसुदे "
            "पुसण्यासाठी DELETE MY DATA पाठवा.\n"
            "इतर विनंत्यांसाठी तुमच्या जिल्हा तक्रार कार्यालयाशी संपर्क साधा."
        ),
    ),
    "deleted": (
        (
            "Done. This number is no longer linked to your reports and unsent drafts were erased. "
            "Registered reports stay on record without your number; keep your tracking IDs if you "
            "need to follow them up at the office."
        ),
        (
            "हो गया. यह नंबर अब आपकी शिकायतों से जुड़ा नहीं है और अधूरे ड्राफ्ट मिटा दिए गए हैं. "
            "दर्ज शिकायतें आपके नंबर के बिना रिकॉर्ड में रहेंगी; कार्यालय में आगे की कार्रवाई के "
            "लिए अपने ट्रैकिंग आईडी संभालकर रखें."
        ),
        (
            "झाले. हा नंबर आता तुमच्या तक्रारींशी जोडलेला नाही आणि अपूर्ण मसुदे पुसले आहेत. "
            "नोंदवलेल्या तक्रारी तुमच्या नंबरशिवाय नोंदीत राहतील; कार्यालयात पाठपुरावा करण्यासाठी "
            "तुमचे ट्रॅकिंग आयडी जपून ठेवा."
        ),
    ),
    "no_cases": (
        "You have no reports yet. Describe a problem here to register one.",
        "आपकी अभी कोई शिकायत नहीं है. दर्ज करने के लिए समस्या यहीं लिखकर भेजें.",
        "तुमची अद्याप कोणतीही तक्रार नाही. नोंदवण्यासाठी समस्या इथेच लिहून पाठवा.",
    ),
    "list_head": (
        "Your recent reports:",
        "आपकी हाल की शिकायतें:",
        "तुमच्या अलीकडील तक्रारी:",
    ),
    "list_hint": (
        "Send a tracking ID to see details.",
        "विवरण देखने के लिए ट्रैकिंग आईडी भेजें.",
        "तपशील पाहण्यासाठी ट्रॅकिंग आयडी पाठवा.",
    ),
    "unknown_case": (
        "I could not find {id} among your reports. Send STATUS to see your reports.",
        "{id} आपकी शिकायतों में नहीं मिली. अपनी शिकायतें देखने के लिए STATUS भेजें.",
        "{id} तुमच्या तक्रारींमध्ये सापडली नाही. तुमच्या तक्रारी पाहण्यासाठी STATUS पाठवा.",
    ),
    "which_case": (
        (
            "You have more than one report this could apply to. Add the tracking ID, "
            "for example: CLOSE GRV-…"
        ),
        "यह आपकी एक से अधिक शिकायतों पर लागू हो सकता है. ट्रैकिंग आईडी जोड़ें, जैसे: CLOSE GRV-…",
        "हे तुमच्या एकापेक्षा जास्त तक्रारींना लागू होऊ शकते. ट्रॅकिंग आयडी जोडा, उदा.: CLOSE GRV-…",
    ),
    "none_eligible": (
        "None of your reports can take that action right now. Send STATUS to see where they stand.",
        "अभी आपकी किसी भी शिकायत पर यह कार्रवाई संभव नहीं है. स्थिति देखने के लिए STATUS भेजें.",
        "सध्या तुमच्या कोणत्याही तक्रारीवर ही कृती शक्य नाही. स्थिती पाहण्यासाठी STATUS पाठवा.",
    ),
    "ask_reply": (
        "Send your answer for {id} as your next message.",
        "{id} के लिए अपना उत्तर अगले संदेश में भेजें.",
        "{id} साठी तुमचे उत्तर पुढील संदेशात पाठवा.",
    ),
    "ask_reopen": (
        "Tell me why {id} should be reopened, in your next message.",
        "अगले संदेश में बताएँ कि {id} को दोबारा क्यों खोला जाए.",
        "{id} पुन्हा का उघडावी हे पुढील संदेशात सांगा.",
    ),
    "ask_rate": (
        "Send RATE and a number from 1 to 5, for example: RATE 4",
        "RATE और 1 से 5 के बीच एक अंक भेजें, जैसे: RATE 4",
        "RATE आणि 1 ते 5 मधील एक अंक पाठवा, उदा.: RATE 4",
    ),
    "reply_sent": (
        "Thank you. Your answer was added to {id}.",
        "धन्यवाद. आपका उत्तर {id} में जोड़ दिया गया है.",
        "धन्यवाद. तुमचे उत्तर {id} मध्ये जोडले आहे.",
    ),
    "rate_thanks": (
        "Thank you for rating {id}.",
        "{id} को रेटिंग देने के लिए धन्यवाद.",
        "{id} ला रेटिंग दिल्याबद्दल धन्यवाद.",
    ),
    "closed": (
        "{id} is now closed. Thank you.",
        "{id} अब बंद कर दी गई है. धन्यवाद.",
        "{id} आता बंद केली आहे. धन्यवाद.",
    ),
    "reopened": (
        "{id} has been reopened and will be looked at again.",
        "{id} दोबारा खोल दी गई है और इस पर फिर से कार्रवाई होगी.",
        "{id} पुन्हा उघडली आहे आणि तिच्यावर पुन्हा कार्यवाही होईल.",
    ),
    "check_input": (
        "I could not use that. Please check it and send it again.",
        "मैं इसे उपयोग नहीं कर सका. कृपया जाँचकर दोबारा भेजें.",
        "हे वापरता आले नाही. कृपया तपासून पुन्हा पाठवा.",
    ),
    "not_now": (
        "That is not possible for {id} right now (status: {status}).",
        "{id} के लिए यह अभी संभव नहीं है (स्थिति: {status}).",
        "{id} साठी हे सध्या शक्य नाही (स्थिती: {status}).",
    ),
    "status_head": (
        "{id}\nStatus: {status}",
        "{id}\nस्थिति: {status}",
        "{id}\nस्थिती: {status}",
    ),
    "status_issue": (
        "Issue: {issue}",
        "समस्या: {issue}",
        "समस्या: {issue}",
    ),
    "status_due": (
        "Expected by: {due}",
        "अपेक्षित समय: {due}",
        "अपेक्षित वेळ: {due}",
    ),
    "status_question": (
        "The office asked: {question}",
        "कार्यालय ने पूछा है: {question}",
        "कार्यालयाने विचारले आहे: {question}",
    ),
    "status_resolved": (
        (
            "Send CLOSE to confirm it is fixed, or REOPEN with the reason to dispute it. "
            "To rate the service, send RATE and a number from 1 to 5, for example: RATE 4"
        ),
        (
            "समस्या ठीक हो गई हो तो CLOSE भेजें, असहमत हों तो REOPEN और कारण भेजें. "
            "सेवा को रेट करने के लिए RATE और 1 से 5 के बीच एक अंक भेजें, जैसे: RATE 4"
        ),
        (
            "समस्या सुटली असल्यास CLOSE पाठवा, असहमत असल्यास REOPEN आणि कारण पाठवा. "
            "सेवेला रेटिंग देण्यासाठी RATE आणि 1 ते 5 मधील एक अंक पाठवा, उदा.: RATE 4"
        ),
    ),
    "status_closed": (
        "To rate the service, send RATE and a number from 1 to 5, for example: RATE 4",
        "सेवा को रेट करने के लिए RATE और 1 से 5 के बीच एक अंक भेजें, जैसे: RATE 4",
        "सेवेला रेटिंग देण्यासाठी RATE आणि 1 ते 5 मधील एक अंक पाठवा, उदा.: RATE 4",
    ),
    "push_reply_here": (
        "Send your answer here as your next message.",
        "अपना उत्तर यहीं अगले संदेश में भेजें.",
        "तुमचे उत्तर इथेच पुढील संदेशात पाठवा.",
    ),
    "push_reply_cmd": (
        "To answer, send: REPLY and your answer",
        "उत्तर देने के लिए भेजें: REPLY और आपका उत्तर",
        "उत्तर देण्यासाठी पाठवा: REPLY आणि तुमचे उत्तर",
    ),
    "cat_head": (
        "Issue types:",
        "समस्या के प्रकार:",
        "समस्यांचे प्रकार:",
    ),
    "cat_tail": (
        "While reporting, reply with a code from this list to choose one.",
        "शिकायत दर्ज करते समय, चुनने के लिए इस सूची का कोड भेजें.",
        "तक्रार नोंदवताना, निवडण्यासाठी या यादीतील कोड पाठवा.",
    ),
    "error": (
        "Sorry, something went wrong on our side. Please send your message again in a minute.",
        "क्षमा करें, हमारी ओर से कुछ गड़बड़ी हुई. कृपया एक मिनट बाद अपना संदेश दोबारा भेजें.",
        "क्षमस्व, आमच्याकडून काहीतरी चूक झाली. कृपया एका मिनिटानंतर तुमचा संदेश पुन्हा पाठवा.",
    ),
    "too_short": (
        "Please describe the problem in a few more words.",
        "कृपया समस्या को कुछ और शब्दों में बताएँ.",
        "कृपया समस्या आणखी काही शब्दांत सांगा.",
    ),
    "too_long": (
        "The report has reached its maximum length, so that last message was not added.",
        "शिकायत अपनी अधिकतम लंबाई तक पहुँच गई है, इसलिए पिछला संदेश नहीं जोड़ा गया.",
        "तक्रार कमाल लांबीपर्यंत पोहोचली आहे, त्यामुळे शेवटचा संदेश जोडला नाही.",
    ),
    "ask_category": (
        (
            "What kind of problem is this? Reply with the issue type, or send CATEGORIES to see "
            "the list."
        ),
        ("यह किस प्रकार की समस्या है? समस्या का प्रकार लिखकर भेजें, या सूची देखने के लिए CATEGORIES भेजें."),
        (
            "ही कोणत्या प्रकारची समस्या आहे? समस्येचा प्रकार लिहून पाठवा, किंवा यादी पाहण्यासाठी "
            "CATEGORIES पाठवा."
        ),
    ),
    "ask_taluka": (
        "Which taluka is this in? Reply with one of: {areas}",
        "यह किस तालुका में है? इनमें से एक भेजें: {areas}",
        "हे कोणत्या तालुक्यात आहे? यापैकी एक पाठवा: {areas}",
    ),
    "pol_int": (
        "Reply with a number from {lo} to {hi}.",
        "{lo} से {hi} के बीच एक संख्या भेजें.",
        "{lo} ते {hi} मधील एक संख्या पाठवा.",
    ),
    "pol_number": (
        "Reply with a number.",
        "एक संख्या भेजें.",
        "एक संख्या पाठवा.",
    ),
    "pol_bool": (
        "Reply YES or NO.",
        "YES या NO भेजें.",
        "YES किंवा NO पाठवा.",
    ),
    "pol_enum": (
        "Reply with the number of one option:",
        "किसी एक विकल्प का क्रमांक भेजें:",
        "एका पर्यायाचा क्रमांक पाठवा:",
    ),
    "pol_text": (
        "Reply with a short answer.",
        "संक्षिप्त उत्तर भेजें.",
        "थोडक्यात उत्तर पाठवा.",
    ),
    "pol_invalid": (
        "That answer does not fit the question.",
        "यह उत्तर प्रश्न से मेल नहीं खाता.",
        "हे उत्तर प्रश्नाशी जुळत नाही.",
    ),
    "pol_case": (
        "One more detail is needed for {id}:",
        "{id} के लिए एक और जानकारी चाहिए:",
        "{id} साठी आणखी एक माहिती हवी आहे:",
    ),
    "pol_done": (
        "Thank you. {id} has everything it needs.",
        "धन्यवाद. {id} के लिए सारी जानकारी मिल गई है.",
        "धन्यवाद. {id} साठी सर्व माहिती मिळाली आहे.",
    ),
    "sum_head": (
        "Please check your report:",
        "कृपया अपनी शिकायत जाँच लें:",
        "कृपया तुमची तक्रार तपासा:",
    ),
    "sum_protected": (
        "Protected report prepared. Its details are kept private.",
        "संरक्षित शिकायत तैयार है. इसका विवरण गोपनीय रखा गया है.",
        "संरक्षित तक्रार तयार आहे. तिचा तपशील गोपनीय ठेवला आहे.",
    ),
    "sum_area": (
        "Taluka: {area}",
        "तालुका: {area}",
        "तालुका: {area}",
    ),
    "sum_text": (
        "Details: {text}",
        "विवरण: {text}",
        "तपशील: {text}",
    ),
    "sum_loc_yes": (
        "Location: shared",
        "लोकेशन: साझा की गई",
        "लोकेशन: पाठवले आहे",
    ),
    "sum_loc_no": (
        "Location: not shared (you can send a location pin)",
        "लोकेशन: साझा नहीं की गई (आप लोकेशन पिन भेज सकते हैं)",
        "लोकेशन: पाठवले नाही (तुम्ही लोकेशन पिन पाठवू शकता)",
    ),
    "sum_photos": (
        "Attachments: {count}",
        "संलग्नक: {count}",
        "जोडलेल्या फाइल्स: {count}",
    ),
    "confirm_prompt": (
        "Reply YES to register it, send more details to add them, or CANCEL to discard.",
        ("दर्ज करने के लिए YES भेजें, और जानकारी जोड़ने के लिए उसे लिखकर भेजें, या हटाने के लिए CANCEL भेजें."),
        (
            "नोंदवण्यासाठी YES पाठवा, अधिक माहिती जोडण्यासाठी ती लिहून पाठवा, किंवा रद्द करण्यासाठी "
            "CANCEL पाठवा."
        ),
    ),
    "no_draft": (
        "That draft is no longer available. Please describe the problem again.",
        "वह ड्राफ्ट अब उपलब्ध नहीं है. कृपया समस्या दोबारा बताएँ.",
        "तो मसुदा आता उपलब्ध नाही. कृपया समस्या पुन्हा सांगा.",
    ),
    "already": (
        "This report is already registered.\nTracking ID: {id}",
        "यह शिकायत पहले ही दर्ज हो चुकी है.\nट्रैकिंग आईडी: {id}",
        "ही तक्रार आधीच नोंदवली आहे.\nट्रॅकिंग आयडी: {id}",
    ),
    "changed": (
        "The office rules were updated while you were writing, so I checked your report again.",
        "आपके लिखते समय कार्यालय के नियम बदल गए, इसलिए मैंने आपकी शिकायत दोबारा जाँची है.",
        "तुम्ही लिहीत असताना कार्यालयाचे नियम बदलले, म्हणून मी तुमची तक्रार पुन्हा तपासली आहे.",
    ),
    "registered": (
        "Report registered.",
        "शिकायत दर्ज हो गई.",
        "तक्रार नोंदवली गेली.",
    ),
    "track_id": (
        "Tracking ID: {id}",
        "ट्रैकिंग आईडी: {id}",
        "ट्रॅकिंग आयडी: {id}",
    ),
    "reg_status": (
        "Status: {status}",
        "स्थिति: {status}",
        "स्थिती: {status}",
    ),
    "reg_updates": (
        "Updates will be sent here on WhatsApp. Send STATUS any time.",
        "अपडेट यहीं WhatsApp पर भेजे जाएँगे. कभी भी STATUS भेजें.",
        "अपडेट इथेच WhatsApp वर पाठवले जातील. कधीही STATUS पाठवा.",
    ),
    "submit_failed": (
        (
            "The report could not be registered just now. Reply YES to try again, or CANCEL to "
            "discard it."
        ),
        "शिकायत अभी दर्ज नहीं हो सकी. दोबारा प्रयास के लिए YES भेजें, या हटाने के लिए CANCEL भेजें.",
        (
            "तक्रार आत्ता नोंदवता आली नाही. पुन्हा प्रयत्न करण्यासाठी YES पाठवा, किंवा रद्द "
            "करण्यासाठी CANCEL पाठवा."
        ),
    ),
    "attachment_retry": (
        (
            "An attachment could not be used, so it was removed. Reply YES to register the report "
            "without it."
        ),
        ("एक संलग्नक उपयोग नहीं हो सका, इसलिए उसे हटा दिया गया. उसके बिना शिकायत दर्ज करने के लिए YES भेजें."),
        (
            "जोडलेली एक फाइल वापरता आली नाही, म्हणून ती काढली आहे. तिच्याशिवाय तक्रार नोंदवण्यासाठी "
            "YES पाठवा."
        ),
    ),
    "photo_added": (
        "Photo added to your report.",
        "फोटो आपकी शिकायत में जोड़ दी गई है.",
        "फोटो तुमच्या तक्रारीत जोडला आहे.",
    ),
    "photo_idle": (
        "Photo saved. Now describe the problem in a message.",
        "फोटो सहेज ली गई है. अब समस्या एक संदेश में लिखकर भेजें.",
        "फोटो जतन केला आहे. आता समस्या एका संदेशात लिहून पाठवा.",
    ),
    "photo_limit": (
        "A report can carry up to 4 attachments, so this one was not added.",
        "एक शिकायत में अधिकतम 4 संलग्नक हो सकते हैं, इसलिए यह नहीं जोड़ा गया.",
        "एका तक्रारीत जास्तीत जास्त 4 फाइल्स जोडता येतात, त्यामुळे ही जोडली नाही.",
    ),
    "photo_bad": (
        "That photo could not be read. Please send a JPG or PNG photo under 8 MB.",
        "वह फोटो पढ़ी नहीं जा सकी. कृपया 8 MB से छोटी JPG या PNG फोटो भेजें.",
        "तो फोटो वाचता आला नाही. कृपया 8 MB पेक्षा लहान JPG किंवा PNG फोटो पाठवा.",
    ),
    "storage_off": (
        "Attachments cannot be saved right now. You can still describe the problem in text.",
        "अभी संलग्नक सहेजे नहीं जा सकते. आप समस्या लिखकर भेज सकते हैं.",
        "सध्या फाइल्स जतन करता येत नाहीत. तुम्ही समस्या लिहून पाठवू शकता.",
    ),
    "media_unsupported": (
        (
            "I can only accept photos (JPG or PNG), voice notes and location pins. "
            "Please describe the problem in text."
        ),
        ("मैं केवल फोटो (JPG या PNG), वॉइस नोट और लोकेशन पिन स्वीकार कर सकता हूँ. कृपया समस्या लिखकर भेजें."),
        ("मी फक्त फोटो (JPG किंवा PNG), व्हॉइस नोट आणि लोकेशन पिन स्वीकारू शकतो. कृपया समस्या लिहून पाठवा."),
    ),
    "location_saved": (
        "Location saved. Now describe the problem in a message.",
        "लोकेशन सहेज ली गई है. अब समस्या एक संदेश में लिखकर भेजें.",
        "लोकेशन जतन केले आहे. आता समस्या एका संदेशात लिहून पाठवा.",
    ),
    "voice_ask": (
        (
            "To use voice notes, they are sent to a speech-to-text service and the recording is "
            "kept with your report. Reply YES to allow this, or NO to discard the voice note and "
            "type instead."
        ),
        (
            "वॉइस नोट का उपयोग करने के लिए उन्हें स्पीच-टू-टेक्स्ट सेवा को भेजा जाता है और "
            "रिकॉर्डिंग आपकी शिकायत के साथ रखी जाती है. अनुमति देने के लिए YES भेजें, या वॉइस नोट "
            "हटाकर टाइप करने के लिए NO भेजें."
        ),
        (
            "व्हॉइस नोट वापरण्यासाठी ते स्पीच-टू-टेक्स्ट सेवेकडे पाठवले जातात आणि रेकॉर्डिंग "
            "तुमच्या तक्रारीसोबत ठेवले जाते. परवानगी देण्यासाठी YES पाठवा, किंवा व्हॉइस नोट काढून "
            "टाइप करण्यासाठी NO पाठवा."
        ),
    ),
    "voice_unavailable": (
        "Voice notes are not available right now. Please type the problem.",
        "वॉइस नोट अभी उपलब्ध नहीं हैं. कृपया समस्या टाइप करें.",
        "व्हॉइस नोट सध्या उपलब्ध नाहीत. कृपया समस्या टाइप करा.",
    ),
    "voice_failed": (
        "I could not understand that voice note. Please try again or type the problem.",
        "मैं वह वॉइस नोट समझ नहीं सका. कृपया दोबारा प्रयास करें या समस्या टाइप करें.",
        "तो व्हॉइस नोट समजला नाही. कृपया पुन्हा प्रयत्न करा किंवा समस्या टाइप करा.",
    ),
    "voice_discarded": (
        "Voice note discarded. Please type the problem.",
        "वॉइस नोट हटा दिया गया. कृपया समस्या टाइप करें.",
        "व्हॉइस नोट काढून टाकला. कृपया समस्या टाइप करा.",
    ),
    "voice_heard": (
        "I heard: {text}",
        "मैंने सुना: {text}",
        "मी ऐकले: {text}",
    ),
    "nothing_to_confirm": (
        (
            "There is nothing to confirm right now. Describe a problem to start a report, "
            "or send HELP."
        ),
        "अभी पुष्टि करने के लिए कुछ नहीं है. शिकायत शुरू करने के लिए समस्या लिखें, या HELP भेजें.",
        "सध्या पुष्टी करण्यासारखे काही नाही. तक्रार सुरू करण्यासाठी समस्या लिहा, किंवा HELP पाठवा.",
    ),
    "edit_hint": (
        "Send the correction as a message and I will add it, or send CANCEL to discard the draft.",
        "सुधार एक संदेश में भेजें, मैं उसे जोड़ दूँगा; या ड्राफ्ट हटाने के लिए CANCEL भेजें.",
        "दुरुस्ती एका संदेशात पाठवा, मी ती जोडेन; किंवा मसुदा रद्द करण्यासाठी CANCEL पाठवा.",
    ),
    "private_update": (
        "CivicAI: You have a private update on your case.",
        "CivicAI: आपकी शिकायत पर एक निजी अपडेट है.",
        "CivicAI: तुमच्या तक्रारीबाबत एक खाजगी अपडेट आहे.",
    ),
    "private_hint": (
        "Send STATUS to check.",
        "देखने के लिए STATUS भेजें.",
        "पाहण्यासाठी STATUS पाठवा.",
    ),
    "push_generic": (
        "CivicAI · There is an update on your report.",
        "CivicAI · आपकी शिकायत पर एक अपडेट है.",
        "CivicAI · तुमच्या तक्रारीबाबत एक अपडेट आहे.",
    ),
    # Tap buttons and list pickers. Button titles stay within WhatsApp's 20 characters.
    "sum_dept": ("Department: {dept}", "विभाग: {dept}", "विभाग: {dept}"),
    "card_ask": (
        "Submit this report?",
        "क्या यह शिकायत दर्ज करें?",
        "ही तक्रार नोंदवायची का?",
    ),
    "btn_confirm": ("Confirm & Submit", "पुष्टि करें", "पुष्टी करा"),
    "btn_edit": ("Edit", "बदलें", "बदला"),
    "btn_cancel": ("Cancel", "रद्द करें", "रद्द करा"),
    "btn_yes": ("Yes", "हाँ", "होय"),
    "btn_no": ("No", "नहीं", "नाही"),
    "btn_fixed": ("Fixed", "ठीक हो गया", "दुरुस्त झाले"),
    "btn_not_fixed": ("Not fixed", "ठीक नहीं हुआ", "दुरुस्त नाही"),
    "list_area": (
        "Please choose your area / taluka:",
        "कृपया अपना क्षेत्र / तालुका चुनें:",
        "कृपया तुमचा परिसर / तालुका निवडा:",
    ),
    "list_area_btn": ("Select Area", "क्षेत्र चुनें", "परिसर निवडा"),
    "list_service": (
        "What kind of problem is this? Choose the closest one:",
        "यह किस तरह की समस्या है? सबसे नज़दीकी विकल्प चुनें:",
        "ही कोणत्या प्रकारची समस्या आहे? सर्वात जवळचा पर्याय निवडा:",
    ),
    "list_service_btn": ("Select Issue", "समस्या चुनें", "समस्या निवडा"),
    "list_pick_btn": ("Choose", "चुनें", "निवडा"),
    "list_more": ("More…", "और…", "आणखी…"),
    "fixed_ask": (
        "Is {id} fixed now?",
        "क्या {id} की समस्या अब ठीक हो गई है?",
        "{id} ची समस्या आता दुरुस्त झाली आहे का?",
    ),
    "lang_ask": (
        "Choose your language · भाषा चुनें · भाषा निवडा",
        "Choose your language · भाषा चुनें · भाषा निवडा",
        "Choose your language · भाषा चुनें · भाषा निवडा",
    ),
}

STATUS = {
    "SUBMITTED": ("Submitted", "दर्ज", "नोंदवली"),
    "TRIAGE": ("Being reviewed", "जाँच में", "तपासणीत"),
    "UNDER_REVIEW": ("Under review", "समीक्षा में", "पुनरावलोकनात"),
    "ASSIGNED": ("Assigned to the department", "विभाग को सौंपी गई", "विभागाकडे सोपवली"),
    "IN_PROGRESS": ("Work in progress", "कार्य जारी है", "काम सुरू आहे"),
    "AWAITING_CLARIFICATION": (
        "Waiting for your answer",
        "आपके उत्तर की प्रतीक्षा",
        "तुमच्या उत्तराची प्रतीक्षा",
    ),
    "RESOLVED": ("Resolved", "समाधान हो गया", "निराकरण झाले"),
    "CLOSED": ("Closed", "बंद", "बंद"),
    "REOPENED": ("Reopened", "दोबारा खोली गई", "पुन्हा उघडली"),
}


def _index(lang: str) -> int:
    return LANGS.index(lang) if lang in LANGS else 0


def t(lang: str, key: str, **kw) -> str:
    line = TEXT[key][_index(lang)]
    return line.format(**kw) if kw else line


def _taps() -> dict[str, str]:
    """Button titles, in every language, mapped to the typed command they stand for."""
    pairs = (
        ("btn_confirm", "yes"),
        ("btn_fixed", "close"),
        ("btn_not_fixed", "reopen"),
        ("btn_yes", "yes"),
        ("btn_no", "no"),
        ("btn_edit", "edit"),
        ("btn_cancel", "cancel"),
    )
    out: dict[str, str] = {}
    for key, command in pairs:
        for title in TEXT[key]:
            out[" ".join(title.casefold().split())] = command
    return out


# A tapped button can come back as its title only; then the title is read as the command.
TAPS = _taps()


def status_label(lang: str, status: str) -> str:
    labels = STATUS.get(status)
    return labels[_index(lang)] if labels else str(status).replace("_", " ").title()
