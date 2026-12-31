"""Marathi and Hindi typed in Latin letters, the way most people type them on a phone.

A statistical detector reads "amchya galli madhe pani yet nahi" as English, so the
citizen would be answered in the wrong language. This is a word list, not a model:
it only speaks up when the words are clear, and otherwise leaves the decision to
the detector.
"""

import re


def vocab(text: str) -> frozenset[str]:
    return frozenset(text.split())


# Words that only Marathi uses.
MR = vocab(
    """
    aahe ahe aahet ahet nahiye nahit nahiy nako nakoy
    amchya aamchya amcha aamcha amchi aamchi amche aamche amhi aamhi amhala aamhala
    mazya majhya maza majha mazi majhi maze majhe mala
    tumcha tumchya tumchi tumche tumhi tumhala tula
    tyacha tyachi tyache tyanche tyancha tyanchi tyala tyanna
    ithe tithe kuthe ikde tikde kasa kashi kase kay kaay kon kiti kadhi
    khup khoop madhe madhye mdhe sathi saathi pasun paryant
    zala jhala zali jhali zale jhale zalay jhalay zaliye jhaliye
    ala aala aali aale alay aalay yet yete yeto yetay yenar
    kela keli kele kelay karat karto kartoy karaycha karayla kara
    hoti hote hotay honar hoil
    pahije pahijet havay havi
    ata atta udya kaal parva roj
    ani aani kiva kinva mhanun mhanje tari
    parat punha lavkar lavkarat laukar
    bagha baghun dya ghya sanga sangaycha kalva
    futla futli futle futliye futlay futlela futleli
    tutla tutli tutle tutlay tutlela tutleli
    padla padli padle padlay padlela
    sachla sachle sachlay sachlela tumbla tumbli tumblay tumbleli
    uchalla uchalat uchalala nela
    khadda khadde kachara gatar vij veej pathdiva pathdive diva
    divas divsa athavda aathavda mahinyapasun
    gavat gallit gharat rastyavar rastyat samor javal jawal shejari
    motha mothi mothe lahan changla vait ghan vas
    krupaya takrar takraar tatkal
    """
)

# Words that only Hindi uses.
HI = vocab(
    """
    hai hain hein tha thi nahin nhi
    hamare hamara hamari humare humara humari hum humko humein hame hamein
    mera mere meri mujhe mujhko
    tumhara tumhare tumhari aapka aapke aapki apna apne apni
    uska uske uski unka unke unki
    yahan yaha yahaan wahan waha vahan kahan kaha idhar udhar
    kaise kaisa kaisi kya kyu kyun kyon kaun kitna kitne kitni
    bahut bohot bahot mein ke ko se par pe tak liye saath sath
    raha rahi rahe rha rhi rhe gaya gayi gaye gya gyi hua hui
    karo kariye kijiye karna karne karta karti karein karen kiya
    chahiye wala wali wale abhi kab jab phir bhi sirf lekin aur
    dino hafte hafta mahine saal roz
    sadak sadke gadda gadde gaddha gaddhe kooda kuda bijli
    ganda gandi gande gandagi badbu
    toota tuta tuti tooti phoot phut phoota phooti
    aaya aayi aaye aati aate milta milti mila mili
    dijiye dena lena batao bataiye dekho dekhiye
    kripya shikayat jaldi turant
    """
)

# Words both languages share: they show the text is not English, not which one it is.
BOTH = vocab(
    """
    nahi naahi pani paani rasta raste kachra nali naali galli gali gaon gaav ghar
    kharab band chalu kal aaj ka ki ne na ho hota aata karte
    samasya dhanyavad durgandhi light batti
    """
)

# Common English words. A mostly English sentence that borrows a local word stays English.
EN = vocab(
    """
    the is are was were has have had been be this that there these those with from
    for and not but of in on at to my our your their his her it its we they you i
    near since please no any here which what when where why how will can should
    would a an by as or if so do does did very too also because after before again
    still only all some more many me he she us them
    """
)

# Local words that are also spelled like English ones: "not working yet", "a loud hum".
# They support a reading that another word has started, and never start one themselves.
WEAK = vocab("yet diva tula hum par pe mere jab dino ho na ne light")

# Marathi joins its case endings to the noun: panyachi, gharasamor, divsapasun.
ENDINGS = (
    "chya",
    "yachi",
    "yacha",
    "yache",
    "madhe",
    "madhye",
    "sathi",
    "pasun",
    "samor",
    "lela",
    "leli",
    "lele",
)


def romanized(text: str) -> str | None:
    """Return "mr" or "hi" for clear Latin-letter Marathi or Hindi.

    "mixed" means the words are local but fit both languages, so the caller keeps
    whatever language it already had. None means: not sure, ask the detector.
    """
    words = set(re.findall(r"[a-z]+", text.lower()))
    joined = sum(1 for w in words - MR if len(w) >= 6 and w.endswith(ENDINGS) and w not in HI)
    marathi = len(words & MR) + joined
    hindi = len(words & HI)
    local = marathi + hindi + len(words & BOTH)
    if not joined and not words & (MR | HI | BOTH) - WEAK:
        return None
    if local < 2 or len(words & EN) >= local:
        return None
    if marathi == hindi:
        return "mixed"
    return "mr" if marathi > hindi else "hi"
