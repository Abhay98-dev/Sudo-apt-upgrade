"""Fixed notification copy. Never interpolate user-supplied data into simulated channels."""

TEXT = {
    "FORMER_REOPENED": (
        "A report you previously handled was reopened.",
        "आपकी पिछली शिकायत फिर खुली है।",
        "तुम्ही हाताळलेली तक्रार पुन्हा उघडली आहे.",
    ),
    "SUBMITTED": ("Report registered.", "शिकायत दर्ज हुई।", "तक्रार नोंदली."),
    "TRIAGE": ("Routing is being checked.", "विभाग की जाँच जारी है।", "विभागाची तपासणी सुरू आहे."),
    "ASSIGNED": (
        "An officer has been assigned.",
        "अधिकारी नियुक्त किया गया।",
        "अधिकारी नियुक्त केला आहे.",
    ),
    "IN_PROGRESS": ("Work has started.", "काम शुरू हुआ।", "काम सुरू झाले."),
    "UNDER_REVIEW": (
        "The report needs human review.",
        "शिकायत की समीक्षा होगी।",
        "तक्रारीचे पुनरावलोकन होईल.",
    ),
    "AWAITING_CLARIFICATION": (
        "Please sign in to answer a question.",
        "कृपया लॉग इन करके उत्तर दें।",
        "कृपया लॉग इन करून उत्तर द्या.",
    ),
    "SLA_WARNING": (
        "The service deadline is at risk.",
        "समय सीमा चूकने की आशंका है।",
        "मुदत चुकण्याची शक्यता आहे.",
    ),
    "OVERDUE": ("The service deadline has passed.", "समय सीमा बीत गई है।", "मुदत संपली आहे."),
    "RESOLVED": (
        "Review the proposed resolution and confirm or dispute it.",
        "समाधान की पुष्टि करें या आपत्ति दर्ज करें।",
        "उपायाची पुष्टी करा किंवा आक्षेप नोंदवा.",
    ),
    "CLOSED": ("The report is closed.", "शिकायत बंद हुई।", "तक्रार बंद झाली."),
    "REOPENED": (
        "The disputed report is open again.",
        "आपत्ति के बाद शिकायत फिर खुली।",
        "आक्षेपानंतर तक्रार पुन्हा उघडली.",
    ),
    "ESCALATED": (
        "A supervisor must review the delay.",
        "वरिष्ठ अधिकारी देरी की जाँच करें।",
        "वरिष्ठ अधिकाऱ्यांनी विलंब तपासावा.",
    ),
    # Extension 05. Sent while a citizen has not answered. The case does not move.
    "REPLY_REMINDER": (
        "Reminder: we are still waiting for your answer. Your report stays open.",
        "अनुस्मारक: हमें अभी भी आपके उत्तर की प्रतीक्षा है। आपकी शिकायत खुली रहेगी।",
        "स्मरणपत्र: आम्ही अजूनही तुमच्या उत्तराची वाट पाहत आहोत. तुमची तक्रार खुली राहील.",
    ),
    "CONFIRM_REMINDER": (
        "Reminder: please confirm or dispute the resolution. Your report stays open until you do.",
        "अनुस्मारक: कृपया समाधान की पुष्टि करें या आपत्ति दर्ज करें। तब तक आपकी शिकायत खुली रहेगी।",
        "स्मरणपत्र: कृपया निराकरणाची पुष्टी करा किंवा हरकत नोंदवा. तोपर्यंत तुमची तक्रार खुली राहील.",
    ),
    "SILENT_CITIZEN": (
        "A citizen has not replied. Please review this case.",
        "नागरिक ने उत्तर नहीं दिया है। कृपया इस मामले की समीक्षा करें।",
        "नागरिकाने उत्तर दिलेले नाही. कृपया या प्रकरणाचा आढावा घ्या.",
    ),
    "TASK_ASSIGNED": (
        "A task on a case has been given to you. Open My tasks to see it.",
        "एक मामले का कार्य आपको सौंपा गया है। इसे देखने के लिए मेरे कार्य खोलें।",
        "एका प्रकरणातील काम तुम्हाला देण्यात आले आहे. ते पाहण्यासाठी माझी कामे उघडा.",
    ),
    "TASK_READY": (
        "A task you own can start now. The work it was waiting on is complete.",
        "आपका एक कार्य अब शुरू किया जा सकता है। जिस काम की प्रतीक्षा थी वह पूरा हो गया है।",
        "तुमचे एक काम आता सुरू करता येईल. ज्या कामाची वाट होती ते पूर्ण झाले आहे.",
    ),
    "TASK_LOOP": (
        "Departments kept returning a task without progress. Transfers are stopped and a senior officer is now responsible.",
        "विभाग बिना प्रगति के एक कार्य लौटाते रहे। स्थानांतरण रोक दिए गए हैं और अब एक वरिष्ठ अधिकारी जिम्मेदार है।",
        "विभाग कोणतीही प्रगती न करता एक काम परत पाठवत राहिले. हस्तांतरण थांबवले आहे आणि आता वरिष्ठ अधिकारी जबाबदार आहे.",
    ),
}
TEXT["RESOLUTION_PROPOSED"] = TEXT["RESOLVED"]
TEXT["REVIEW"] = TEXT["UNDER_REVIEW"]
TEXT["MANUAL_REQUIRED"] = TEXT["UNDER_REVIEW"]


def simulate(code, language):
    i = {"hi": 1, "mr": 2}.get(language, 0)
    text = TEXT.get(
        code,
        ("Sign in for an update.", "नई जानकारी के लिए लॉग इन करें।", "नवीन माहितीसाठी लॉग इन करा."),
    )[i]
    return {
        "email": "simulated",
        "WhatsApp": "simulated",
        "template": code,
        "email_subject": ("CivicAI update", "CivicAI सूचना", "CivicAI सूचना")[i],
        "email_body": text,
        "whatsapp_body": "CivicAI · " + text,
    }
