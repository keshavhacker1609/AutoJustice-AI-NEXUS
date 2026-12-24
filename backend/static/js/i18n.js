/* Translations for the complaint form. Missing keys fall back to English. */

const TRANSLATIONS = {

  // ── English (default) ─────────────────────────────────────────────────────
  en: {
    lang_name: "English",
    account_nav: "My complaints",
    privacy_nav: "Privacy",
    terms_nav: "Terms of use",
    access_nav: "Accessibility",
    grievance: "Grievance officer:",
    sign_in: "Sign in",
    sign_out: "Sign out",
    sign_out_all: "Sign out on all devices",
    export_data: "Download my data",
    signin_lead: "Sign in with the email address you used to file. There is no password.",
    session_ended: "Your session has ended. Please sign in again.",
    signed_in_as: "Signed in as",
    id_title: "Confirm your identity",
    id_intro: "Your complaint is registered once an officer has checked who you are. You do this once.",
    id_choose: "Choose a document",
    id_document: "Document",
    id_number: "Document number",
    id_name: "Name as printed on the document",
    id_photo: "Photo or scan of the document",
    id_photo_hint: "JPG, PNG or PDF, up to 10 MB. All four corners and the text must be readable. Do not send Aadhaar.",
    id_consent: "I agree that an officer may check this document to confirm who I am. The image is deleted after the check.",
    id_send: "Send for checking",
    id_pending: "Your document is being checked",
    id_pending_text: "We will email you when an officer has checked it.",
    id_verified: "Identity confirmed",
    id_verified_text: "Your complaints are registered as soon as you file them.",
    id_ending: "ending",
    id_rejected: "We could not confirm the last document:",
    complaints_title: "Complaints",
    complaints_none: "You have not filed a complaint with this address.",
    not_registered: "This complaint is saved but not yet registered.",
    closed_because: "Closed:",
    back_list: "All my complaints",
    station: "Police station",
    msg_title: "Messages",
    msg_none: "No messages yet. An officer may write to you here.",
    msg_write: "Write to the officer",
    msg_send: "Send message",
    msg_you: "You",
    msg_officer: "Police station",
    msg_new_one: "new message",
    msg_new_many: "new messages",
    files_none: "You did not send any files.",
    files_add: "Add more evidence",
    files_send: "Send files",
    stage_received: "Received",
    stage_waiting: "Waiting for your identity",
    stage_registered: "Registered",
    stage_investigation: "Under investigation",
    stage_closed: "Closed",
    stage_transferred: "Transferred to",
    next_title: "One more step: confirm your identity",
    next_text: "Your complaint is saved. It is registered once an officer has checked your identity document.",
    next_done: "Your identity is already confirmed, so this complaint is being registered.",
    open_account: "Open my complaints",
    consent_text: "I agree that the police may use these details to investigate this complaint.",

    page_title: "File a cybercrime complaint",

    // Nav + header
    track_case_nav: "Track case",
    officer_login: "Officer sign in",
    portal_name: "AutoJustice Nexus",

    // Page title bar
    file_complaint_heading: "File a cybercrime complaint",
    file_complaint_sub: "You will receive a case number when you finish.",

    // Step labels
    step_your_details: "Your details",
    step_incident: "Incident",
    step_evidence: "Evidence",
    step_review: "Review",

    // Step 1 — Email OTP
    email_label: "Email address",
    send_otp_btn: "Send code",
    otp_sent_sub: "Check your inbox and spam folder. The code is valid for 5 minutes.",
    enter_otp_label: "Enter the 6-digit code",
    verify_otp_btn: "Verify",
    resend_otp_btn: "Send again",
    change_email_btn: "Use a different address",

    // Step 2 — Complainant Details
    full_name: "Full name",
    mobile_label: "Mobile number",
    mobile_hint: "An officer may call you on this number.",
    address_label: "Address",

    // Step 3 — Incident
    incident_date_label: "Date of incident",
    incident_location_label: "City",
    desc_label: "What happened?",
    back_btn: "Back",

    // Step 5 — Review
    submit_btn: "Submit complaint",

    // Result
    track_this_case: "Track this case",

    // Validation
    err_email_required: "Please enter your email address.",
    err_email_invalid: "Enter a valid email address.",
    err_name_required: "Enter your full name.",
    err_desc_short: "Describe the incident in at least 20 characters.",
    err_otp_required: "Enter the 6-digit code.",
    urgent_help: "Lost money in the last few hours? Call {helpline} now, before filling in this form. If anyone is in danger, call {emergency}.",
    step_verify: "Verify email",
    verify_title: "Verify your email address",
    verify_intro: "We send a 6-digit code to confirm it is yours.",
    resend_in: "Send again in",
    verified: "verified",
    verify_phone: "Verify your mobile number",
    optional: "(optional)",
    verify_digilocker: "Verify your identity with DigiLocker",
    digilocker_hint: "Opens DigiLocker in a new window. We receive your name, date of birth and gender.",
    open_digilocker: "Open DigiLocker",
    continue_btn: "Continue",
    privacy_notice: "Used only to investigate this complaint and contact you about it.",
    address_hint: "Include the city and state, so the complaint reaches the right police station.",
    desc_help: "Say how you were contacted, what was said, and how much money was lost. Include phone numbers, UPI IDs, links, usernames and transaction numbers if you have them. Never write your PIN, OTP or password.",
    evidence_help: "Screenshots, bank messages, statements, chats or videos. Send the originals if you can. You can skip this.",
    choose_files: "Choose files",
    checking: "Checking",
    remove: "Remove",
    will_not_send: "Will not be sent:",
    review_title: "Check your complaint",
    not_given: "Not given",
    false_info_notice: "Knowingly giving false information to a public servant is an offence under section 217 of the Bharatiya Nyaya Sanhita.",
    declaration: "What I have written is true to the best of my knowledge.",
    submitting: "Submitting",
    receipt_title: "Complaint received",
    your_case_number: "Your case number",
    receipt_next: "Write this number down. We have also sent it to your email.",
    download_ack: "Download acknowledgement (PDF)",
    files_not_accepted: "Files not accepted:",
    hash_label: "Complaint fingerprint (SHA-256):",
    footer_note: "You can also report cybercrime on the national portal at",
    err_phone: "Enter a 10-digit Indian mobile number.",
    err_date_future: "The date cannot be in the future.",
    err_files_checking: "Please wait until your files have been checked.",
    err_too_many_files: "The maximum number of files is",
    err_file_size: "larger than",
    err_declare: "Please confirm the declaration before submitting.",
    err_offline: "Cannot reach the server. Check your connection and try again.",
    err_generic: "Something went wrong. Please try again.",
    file_nav: "File a complaint",
    home_title: "Report cybercrime to the police",
    home_lead: "Tell us what happened in your own words. You get a case number at once, and the complaint is registered when your identity is confirmed.",
    call_title: "Money just taken?",
    call_text: "Call the cyber fraud helpline first. Banks can sometimes stop a transfer if they are told quickly.",
    call_danger: "If anyone is in danger, call {emergency}.",
    how_title: "After you file",
    how_1: "You get a case number",
    how_1_text: "We also email it to you, and record a digital fingerprint of every file you send.",
    how_2: "You confirm who you are",
    how_2_text: "Send one identity document. An officer checks it, and the image is then deleted. Urgent cases go to an officer without waiting for this.",
    how_3: "Your complaint is registered",
    how_3_text: "An officer reviews it. You can read and answer messages, and add evidence, in your account.",
    ready_title: "Keep these ready",
    ready_1: "Date and time of the incident",
    ready_2: "Phone numbers, UPI IDs, links or usernames used by the other person",
    ready_3: "Transaction numbers and bank messages",
    ready_4: "Original screenshots, not cropped or edited",
    types_title: "What you can report",
    types_1: "Bank, card and UPI fraud",
    types_2: "Shopping, job, loan and investment scams",
    types_3: "Blackmail, threats, stalking and abuse",
    types_4: "Hacked accounts, fake profiles and identity misuse",
    types_5: "Any harm to a child online",
    never_title: "We never ask for",
    never_text: "Your PIN, card number, password, or a fee. If someone claiming to be from the police asks for these, do not give them.",
    track_title: "Track a complaint",
    case_number: "Case number",
    check_status: "Check status",
    track_hint: "On your receipt and in the email we sent, for example CY-2026-12345678.",
    helpline_text: "Money just taken? Call now, before anything else. Banks can sometimes stop the transfer.",
    have_case: "Already have a case number?",
    what_happened: "What happened?",
    type_money: "Money left my account",
    type_money_sub: "Card, UPI, OTP or bank fraud",
    type_scam: "I paid and was cheated",
    type_scam_sub: "Shopping, job, loan or investment scams",
    type_threat: "Someone is threatening me",
    type_threat_sub: "Blackmail, stalking, abuse or private photos",
    type_account: "My account or computer was hacked",
    type_account_sub: "Email, social media, WhatsApp or office systems",
    type_identity: "Someone is pretending to be me",
    type_identity_sub: "Fake profiles, or misuse of Aadhaar, PAN or photos",
    type_child: "A child is at risk",
    type_child_sub: "Grooming, sexual content or threats",
    type_other: "Something else",
    mail_down: "Our email service is not working at the moment, so a complaint may not go through here. Please report at cybercrime.gov.in or call {helpline}.",
    step: "Step",
    choose_closest: "Choose the closest. You can explain in your own words next.",
    tell_us: "Tell us what happened",
    tell_us_sub: "Write it as you would tell a friend, in any language. Start from the beginning.",
    no_secrets: "Never write your PIN, OTP or password.",
    add_evidence: "Add your evidence",
    drop_here: "or drop them here",
    about_you: "How can we reach you?",
    sheet_title: "Your complaint",
    draft: "Draft",
    sheet_type: "Incident",
    sheet_when: "When and where",
    sheet_story: "Statement",
    sheet_found: "Leads found in your statement",
    sheet_contact: "Complainant",
    file_one: "file",
    file_many: "files",
    advice_money: "Call {helpline} first if this happened in the last day, then tell your bank. Come back here afterwards; this page keeps your place.",
    advice_threat: "Do not pay and do not delete the messages. Paying usually leads to more demands. If you feel unsafe, call {emergency}.",
    advice_account: "Change the password from another device and sign out everywhere. Warn your contacts not to send money.",
    advice_identity: "Do not confront the person or ask friends to report the profile yet. Save the profile link and screenshots first.",
    advice_child: "If the child is in danger now, call {emergency}. Childline is {child}. Do not share or forward the images; give only the link here.",
    prompt_when: "when it happened",
    prompt_amount: "how much money",
    prompt_contact: "their number, UPI ID or username",
    prompt_txn: "transaction number",
    prompt_demand: "what they want",
    prompt_link: "link to the profile",
    prompt_which: "which app or system",
    err_choose: "Choose what happened to continue.",
    err_verify_email: "Verify your email: enter it and press Send code.",
  },

  // ── Hindi ─────────────────────────────────────────────────────────────────
  hi: {
    lang_name: "हिंदी",
    account_nav: "मेरी शिकायतें",
    privacy_nav: "गोपनीयता",
    terms_nav: "उपयोग की शर्तें",
    access_nav: "सुगम्यता",
    grievance: "शिकायत निवारण अधिकारी:",
    sign_in: "साइन इन करें",
    sign_out: "साइन आउट",
    sign_out_all: "सभी डिवाइस से साइन आउट",
    export_data: "मेरा डेटा डाउनलोड करें",
    signin_lead: "जिस ईमेल से शिकायत दर्ज की थी उसी से साइन इन करें। पासवर्ड की ज़रूरत नहीं है।",
    session_ended: "आपका सत्र समाप्त हो गया। कृपया फिर साइन इन करें।",
    signed_in_as: "साइन इन:",
    id_title: "अपनी पहचान की पुष्टि करें",
    id_intro: "अधिकारी द्वारा आपकी पहचान जांचने के बाद शिकायत पंजीकृत होती है। यह केवल एक बार करना है।",
    id_choose: "दस्तावेज़ चुनें",
    id_document: "दस्तावेज़",
    id_number: "दस्तावेज़ संख्या",
    id_name: "दस्तावेज़ पर छपा नाम",
    id_photo: "दस्तावेज़ की फ़ोटो या स्कैन",
    id_photo_hint: "JPG, PNG या PDF, अधिकतम 10 MB। चारों कोने और अक्षर साफ़ दिखने चाहिए। आधार न भेजें।",
    id_consent: "मैं सहमत हूं कि अधिकारी मेरी पहचान की पुष्टि के लिए यह दस्तावेज़ जांचें। जांच के बाद फ़ोटो हटा दी जाती है।",
    id_send: "जांच के लिए भेजें",
    id_pending: "आपके दस्तावेज़ की जांच हो रही है",
    id_pending_text: "अधिकारी द्वारा जांच होने पर हम आपको ईमेल करेंगे।",
    id_verified: "पहचान की पुष्टि हो गई",
    id_verified_text: "आपकी शिकायतें दर्ज करते ही पंजीकृत होंगी।",
    id_ending: "अंतिम अक्षर",
    id_rejected: "पिछले दस्तावेज़ की पुष्टि नहीं हो सकी:",
    complaints_title: "शिकायतें",
    complaints_none: "इस ईमेल से कोई शिकायत दर्ज नहीं है।",
    not_registered: "यह शिकायत सहेजी गई है, पर अभी पंजीकृत नहीं है।",
    closed_because: "बंद:",
    back_list: "मेरी सभी शिकायतें",
    station: "पुलिस थाना",
    msg_title: "संदेश",
    msg_none: "अभी कोई संदेश नहीं है। अधिकारी आपको यहां लिख सकते हैं।",
    msg_write: "अधिकारी को लिखें",
    msg_send: "संदेश भेजें",
    msg_you: "आप",
    msg_officer: "पुलिस थाना",
    msg_new_one: "नया संदेश",
    msg_new_many: "नए संदेश",
    files_none: "आपने कोई फ़ाइल नहीं भेजी।",
    files_add: "और साक्ष्य जोड़ें",
    files_send: "फ़ाइलें भेजें",
    stage_received: "प्राप्त",
    stage_waiting: "आपकी पहचान की प्रतीक्षा",
    stage_registered: "पंजीकृत",
    stage_investigation: "जांच जारी",
    stage_closed: "बंद",
    stage_transferred: "स्थानांतरित:",
    next_title: "एक और कदम: अपनी पहचान की पुष्टि करें",
    next_text: "आपकी शिकायत सहेज ली गई है। अधिकारी द्वारा पहचान दस्तावेज़ जांचने के बाद यह पंजीकृत होगी।",
    next_done: "आपकी पहचान की पुष्टि पहले से है, इसलिए यह शिकायत पंजीकृत की जा रही है।",
    open_account: "मेरी शिकायतें खोलें",
    consent_text: "मैं सहमत हूं कि पुलिस इस शिकायत की जांच के लिए इन विवरणों का उपयोग करे।",

    page_title: "साइबर अपराध शिकायत दर्ज करें",

    track_case_nav: "केस ट्रैक करें",
    officer_login: "अधिकारी लॉगिन",
    portal_name: "ऑटोजस्टिस नेक्सस",

    file_complaint_heading: "साइबर अपराध शिकायत दर्ज करें",
    file_complaint_sub: "पूरा होने पर आपको केस नंबर मिलेगा।",

    step_your_details: "आपका विवरण",
    step_incident: "घटना",
    step_evidence: "साक्ष्य",
    step_review: "जांचें",

    email_label: "ईमेल पता",
    send_otp_btn: "कोड भेजें",
    otp_sent_sub: "इनबॉक्स और स्पैम फ़ोल्डर देखें। कोड 5 मिनट तक मान्य है।",
    enter_otp_label: "6 अंकों का कोड दर्ज करें",
    verify_otp_btn: "सत्यापित करें",
    resend_otp_btn: "फिर से भेजें",
    change_email_btn: "दूसरा पता इस्तेमाल करें",

    full_name: "पूरा नाम",
    mobile_label: "मोबाइल नंबर",
    mobile_hint: "जांच अधिकारी आपसे इस नंबर पर संपर्क कर सकते हैं",
    address_label: "पता",

    incident_date_label: "घटना की तारीख",
    incident_location_label: "शहर",
    desc_label: "क्या हुआ?",
    back_btn: "वापस",

    submit_btn: "शिकायत जमा करें",

    track_this_case: "केस की स्थिति देखें",

    err_email_required: "कृपया अपना ईमेल पता दर्ज करें।",
    err_email_invalid: "मान्य ईमेल पता दर्ज करें।",
    err_name_required: "अपना पूरा नाम दर्ज करें।",
    err_desc_short: "घटना का विवरण कम से कम 20 अक्षरों में लिखें।",
    err_otp_required: "6 अंकों का कोड दर्ज करें।",
    urgent_help: "पिछले कुछ घंटों में पैसे गए हैं? यह फ़ॉर्म भरने से पहले तुरंत {helpline} पर कॉल करें। कोई खतरे में हो तो {emergency} पर कॉल करें।",
    step_verify: "ईमेल सत्यापन",
    verify_title: "अपना ईमेल पता सत्यापित करें",
    verify_intro: "पुष्टि के लिए हम 6 अंकों का कोड भेजते हैं।",
    resend_in: "फिर से भेजें",
    verified: "सत्यापित",
    verify_phone: "अपना मोबाइल नंबर सत्यापित करें",
    optional: "(वैकल्पिक)",
    verify_digilocker: "DigiLocker से पहचान सत्यापित करें",
    digilocker_hint: "DigiLocker नई विंडो में खुलेगा। हमें आपका नाम, जन्म तिथि और लिंग मिलता है।",
    open_digilocker: "DigiLocker खोलें",
    continue_btn: "आगे बढ़ें",
    privacy_notice: "इसका उपयोग केवल इस शिकायत की जांच और आपसे संपर्क के लिए होगा।",
    address_hint: "शहर और राज्य लिखें ताकि शिकायत सही थाने तक पहुंचे।",
    desc_help: "लिखें कि आपसे कैसे संपर्क किया गया, क्या कहा गया और कितने पैसे गए। फ़ोन नंबर, UPI ID, लिंक, यूज़रनेम और लेनदेन संख्या हो तो लिखें। अपना PIN, OTP या पासवर्ड कभी न लिखें।",
    evidence_help: "स्क्रीनशॉट, बैंक संदेश, स्टेटमेंट, चैट या वीडियो। हो सके तो मूल फ़ाइलें दें। इसे छोड़ भी सकते हैं।",
    choose_files: "फ़ाइलें चुनें",
    checking: "जांच हो रही है",
    remove: "हटाएं",
    will_not_send: "नहीं भेजी जाएगी:",
    review_title: "अपनी शिकायत जांचें",
    not_given: "नहीं दिया गया",
    false_info_notice: "लोक सेवक को जानबूझकर झूठी जानकारी देना भारतीय न्याय संहिता की धारा 217 के तहत अपराध है।",
    declaration: "मैंने जो लिखा है वह मेरी जानकारी के अनुसार सत्य है।",
    submitting: "जमा हो रही है",
    receipt_title: "शिकायत प्राप्त हुई",
    your_case_number: "आपका केस नंबर",
    receipt_next: "यह नंबर लिख लें। इसे आपके ईमेल पर भी भेजा गया है।",
    download_ack: "पावती डाउनलोड करें (PDF)",
    files_not_accepted: "स्वीकार नहीं की गई फ़ाइलें:",
    hash_label: "शिकायत फ़िंगरप्रिंट (SHA-256):",
    footer_note: "साइबर अपराध की रिपोर्ट राष्ट्रीय पोर्टल पर भी कर सकते हैं:",
    err_phone: "10 अंकों का भारतीय मोबाइल नंबर दर्ज करें।",
    err_date_future: "तारीख भविष्य की नहीं हो सकती।",
    err_files_checking: "फ़ाइलों की जांच पूरी होने तक प्रतीक्षा करें।",
    err_too_many_files: "फ़ाइलों की अधिकतम संख्या:",
    err_file_size: "अधिकतम आकार से बड़ी:",
    err_declare: "जमा करने से पहले घोषणा की पुष्टि करें।",
    err_offline: "सर्वर से संपर्क नहीं हो पा रहा। कनेक्शन जांचकर फिर प्रयास करें।",
    err_generic: "कुछ गड़बड़ हुई। कृपया फिर प्रयास करें।",
    file_nav: "शिकायत दर्ज करें",
    home_title: "साइबर अपराध की पुलिस को रिपोर्ट करें",
    home_lead: "अपने शब्दों में बताएं क्या हुआ। केस नंबर तुरंत मिलता है, और पहचान की पुष्टि होने पर शिकायत पंजीकृत होती है।",
    call_title: "अभी पैसे गए हैं?",
    call_text: "पहले साइबर धोखाधड़ी हेल्पलाइन पर कॉल करें। जल्दी बताने पर बैंक कभी-कभी लेनदेन रोक सकते हैं।",
    call_danger: "कोई खतरे में हो तो {emergency} पर कॉल करें।",
    how_title: "शिकायत के बाद",
    how_1: "आपको केस नंबर मिलता है",
    how_1_text: "यह ईमेल पर भी भेजा जाता है, और आपकी हर फ़ाइल का डिजिटल फ़िंगरप्रिंट दर्ज होता है।",
    how_2: "आप अपनी पहचान की पुष्टि करते हैं",
    how_2_text: "एक पहचान दस्तावेज़ भेजें। अधिकारी उसे जांचते हैं, फिर फ़ोटो हटा दी जाती है। गंभीर मामले इसकी प्रतीक्षा किए बिना अधिकारी तक जाते हैं।",
    how_3: "आपकी शिकायत पंजीकृत होती है",
    how_3_text: "अधिकारी इसे देखते हैं। आप अपने खाते में संदेश पढ़ और भेज सकते हैं और साक्ष्य जोड़ सकते हैं।",
    ready_title: "ये तैयार रखें",
    ready_1: "घटना की तारीख और समय",
    ready_2: "दूसरे व्यक्ति के फ़ोन नंबर, UPI ID, लिंक या यूज़रनेम",
    ready_3: "लेनदेन संख्या और बैंक संदेश",
    ready_4: "मूल स्क्रीनशॉट, बिना काटे या बदले",
    types_title: "आप क्या रिपोर्ट कर सकते हैं",
    types_1: "बैंक, कार्ड और UPI धोखाधड़ी",
    types_2: "खरीदारी, नौकरी, लोन और निवेश के घोटाले",
    types_3: "ब्लैकमेल, धमकी, पीछा करना और गाली-गलौज",
    types_4: "हैक खाते, फर्जी प्रोफ़ाइल और पहचान का दुरुपयोग",
    types_5: "बच्चे को ऑनलाइन कोई भी नुकसान",
    never_title: "हम कभी नहीं मांगते",
    never_text: "आपका PIN, कार्ड नंबर, पासवर्ड या शुल्क। पुलिस बनकर कोई ये मांगे तो न दें।",
    track_title: "शिकायत की स्थिति देखें",
    case_number: "केस नंबर",
    check_status: "स्थिति देखें",
    track_hint: "यह आपकी रसीद और ईमेल में है, जैसे CY-2026-12345678।",
    helpline_text: "अभी पैसे गए हैं? सबसे पहले कॉल करें। बैंक कभी-कभी लेनदेन रोक सकते हैं।",
    have_case: "पहले से केस नंबर है?",
    what_happened: "क्या हुआ?",
    type_money: "मेरे खाते से पैसे गए",
    type_money_sub: "कार्ड, UPI, OTP या बैंक धोखाधड़ी",
    type_scam: "मैंने पैसे दिए और ठगा गया",
    type_scam_sub: "खरीदारी, नौकरी, लोन या निवेश घोटाला",
    type_threat: "कोई मुझे धमका रहा है",
    type_threat_sub: "ब्लैकमेल, पीछा, गाली या निजी तस्वीरें",
    type_account: "मेरा खाता या कंप्यूटर हैक हुआ",
    type_account_sub: "ईमेल, सोशल मीडिया, WhatsApp या दफ़्तर का सिस्टम",
    type_identity: "कोई मेरे नाम से बन रहा है",
    type_identity_sub: "फर्जी प्रोफ़ाइल, या आधार, PAN, फ़ोटो का दुरुपयोग",
    type_child: "बच्चा खतरे में है",
    type_child_sub: "बहलाना, यौन सामग्री या धमकी",
    type_other: "कुछ और",
    mail_down: "हमारी ईमेल सेवा अभी काम नहीं कर रही, इसलिए यहां शिकायत दर्ज न हो पाए। कृपया cybercrime.gov.in पर रिपोर्ट करें या {helpline} पर कॉल करें।",
    step: "चरण",
    choose_closest: "सबसे मिलता-जुलता चुनें। आगे अपने शब्दों में लिख सकते हैं।",
    tell_us: "बताएं क्या हुआ",
    tell_us_sub: "किसी भी भाषा में, जैसे किसी मित्र को बताते हैं। शुरुआत से लिखें।",
    no_secrets: "अपना PIN, OTP या पासवर्ड कभी न लिखें।",
    add_evidence: "साक्ष्य जोड़ें",
    drop_here: "या यहां छोड़ें",
    about_you: "हम आपसे कैसे संपर्क करें?",
    sheet_title: "आपकी शिकायत",
    draft: "मसौदा",
    sheet_type: "घटना",
    sheet_when: "कब और कहां",
    sheet_story: "बयान",
    sheet_found: "आपके बयान में मिले सुराग",
    sheet_contact: "शिकायतकर्ता",
    file_one: "फ़ाइल",
    file_many: "फ़ाइलें",
    advice_money: "पिछले एक दिन में हुआ है तो पहले {helpline} पर कॉल करें, फिर बैंक को बताएं। बाद में यहां लौटें; यह पेज आपका लिखा रखता है।",
    advice_threat: "पैसे न दें और संदेश न मिटाएं। पैसे देने पर मांग बढ़ती है। असुरक्षित लगे तो {emergency} पर कॉल करें।",
    advice_account: "दूसरे डिवाइस से पासवर्ड बदलें और हर जगह से साइन आउट करें। परिचितों को पैसे न भेजने को कहें।",
    advice_identity: "अभी उस व्यक्ति से बात न करें और प्रोफ़ाइल रिपोर्ट न कराएं। पहले लिंक और स्क्रीनशॉट सहेजें।",
    advice_child: "बच्चा अभी खतरे में हो तो {emergency} पर कॉल करें। चाइल्डलाइन {child} है। तस्वीरें आगे न भेजें; यहां केवल लिंक दें।",
    prompt_when: "कब हुआ",
    prompt_amount: "कितने पैसे",
    prompt_contact: "उनका नंबर, UPI ID या यूज़रनेम",
    prompt_txn: "लेनदेन संख्या",
    prompt_demand: "वे क्या चाहते हैं",
    prompt_link: "प्रोफ़ाइल का लिंक",
    prompt_which: "कौन सा ऐप या सिस्टम",
    err_choose: "आगे बढ़ने के लिए चुनें कि क्या हुआ।",
    err_verify_email: "ईमेल सत्यापित करें: पता लिखें और कोड भेजें दबाएं।",
  },

  // ── Tamil ─────────────────────────────────────────────────────────────────
  ta: {
    lang_name: "தமிழ்",
    page_title: "இணைய குற்ற புகாரை தாக்கல் செய்யுங்கள்",
    track_case_nav: "வழக்கை கண்காணி",
    officer_login: "அதிகாரி உள்நுழை",
    portal_name: "ஆட்டோஜஸ்டிஸ் நெக்ஸஸ்",
    file_complaint_heading: "இணைய குற்ற புகாரை தாக்கல் செய்யுங்கள்",
    file_complaint_sub: "புகாரைத் தாக்கல் செய்து புகார் குறிப்பு எண்ணைப் பெற அனைத்து படிகளையும் முடிக்கவும்",
    step_your_details: "உங்கள் விவரங்கள்",
    step_incident: "சம்பவ விவரங்கள்",
    step_evidence: "சான்றுகள் பதிவேற்றம்",
    step_review: "மதிப்பாய்வு மற்றும் சமர்ப்பிப்பு",
    email_label: "மின்னஞ்சல் முகவரி",
    send_otp_btn: "OTP அனுப்பு",
    enter_otp_label: "6-இலக்க OTP ஐ உள்ளிடவும்",
    verify_otp_btn: "OTP சரிபார்க்கவும்",
    resend_otp_btn: "OTP மீண்டும் அனுப்பு",
    change_email_btn: "மின்னஞ்சலை மாற்று",
    full_name: "முழு பெயர்",
    mobile_label: "மொபைல் எண்",
    address_label: "குடியிருப்பு முகவரி",
    incident_date_label: "சம்பவத் தேதி",
    incident_location_label: "சம்பவ இடம் / தளம்",
    desc_label: "சம்பவ விளக்கம்",
    back_btn: "பின்",
    submit_btn: "புகாரைத் தாக்கல் செய்",
    track_this_case: "இந்த வழக்கை கண்காணி",
  },

  // ── Telugu ────────────────────────────────────────────────────────────────
  te: {
    lang_name: "తెలుగు",
    page_title: "సైబర్ నేర ఫిర్యాదు నమోదు చేయండి",
    track_case_nav: "కేసు ట్రాక్ చేయండి",
    officer_login: "అధికారి లాగిన్",
    portal_name: "ఆటోజస్టిస్ నెక్సస్",
    file_complaint_heading: "సైబర్ నేర ఫిర్యాదు నమోదు చేయండి",
    file_complaint_sub: "మీ ఫిర్యాదును సమర్పించి ఫిర్యాదు రిఫరెన్స్ నంబర్ పొందడానికి అన్ని దశలను పూర్తి చేయండి",
    step_your_details: "మీ వివరాలు",
    step_incident: "సంఘటన వివరాలు",
    step_evidence: "సాక్ష్యం అప్‌లోడ్",
    step_review: "సమీక్షించి సమర్పించండి",
    email_label: "ఇమెయిల్ చిరునామా",
    send_otp_btn: "OTP పంపండి",
    enter_otp_label: "6-అంకెల OTP నమోదు చేయండి",
    verify_otp_btn: "OTP ధృవీకరించండి",
    resend_otp_btn: "OTP మళ్ళీ పంపండి",
    change_email_btn: "ఇమెయిల్ మార్చండి",
    full_name: "పూర్తి పేరు",
    mobile_label: "మొబైల్ నంబర్",
    address_label: "నివాస చిరునామా",
    incident_date_label: "సంఘటన తేదీ",
    incident_location_label: "సంఘటన స్థలం / ప్లాట్‌ఫారమ్",
    desc_label: "సంఘటన వివరణ",
    back_btn: "వెనుకకు",
    submit_btn: "ఫిర్యాదు సమర్పించండి",
    track_this_case: "ఈ కేసును ట్రాక్ చేయండి",
  },

  // ── Bengali ───────────────────────────────────────────────────────────────
  bn: {
    lang_name: "বাংলা",
    page_title: "সাইবার অপরাধ অভিযোগ দাখিল করুন",
    track_case_nav: "মামলা ট্র্যাক করুন",
    officer_login: "কর্মকর্তা লগইন",
    portal_name: "অটোজাস্টিস নেক্সাস",
    file_complaint_heading: "সাইবার অপরাধ অভিযোগ দাখিল করুন",
    file_complaint_sub: "আপনার অভিযোগ জমা দিতে এবং অভিযোগ রেফারেন্স নম্বর পেতে সমস্ত ধাপ সম্পূর্ণ করুন",
    step_your_details: "আপনার বিবরণ",
    step_incident: "ঘটনার বিবরণ",
    step_evidence: "প্রমাণ আপলোড",
    step_review: "পর্যালোচনা ও জমা",
    email_label: "ইমেইল ঠিকানা",
    send_otp_btn: "OTP পাঠান",
    enter_otp_label: "6-সংখ্যার OTP লিখুন",
    verify_otp_btn: "OTP যাচাই করুন",
    resend_otp_btn: "OTP আবার পাঠান",
    change_email_btn: "ইমেইল পরিবর্তন করুন",
    full_name: "পূর্ণ নাম",
    mobile_label: "মোবাইল নম্বর",
    address_label: "আবাসিক ঠিকানা",
    incident_date_label: "ঘটনার তারিখ",
    incident_location_label: "ঘটনার স্থান / প্ল্যাটফর্ম",
    desc_label: "ঘটনার বিবরণ",
    back_btn: "পেছনে",
    submit_btn: "অভিযোগ দাখিল করুন",
    track_this_case: "এই মামলা ট্র্যাক করুন",
  },

  // ── Kannada ───────────────────────────────────────────────────────────────
  kn: {
    lang_name: "ಕನ್ನಡ",
    page_title: "ಸೈಬರ್ ಅಪರಾಧ ದೂರು ಸಲ್ಲಿಸಿ",
    track_case_nav: "ಪ್ರಕರಣ ಟ್ರ್ಯಾಕ್ ಮಾಡಿ",
    officer_login: "ಅಧಿಕಾರಿ ಲಾಗಿನ್",
    portal_name: "ಆಟೋಜಸ್ಟಿಸ್ ನೆಕ್ಸಸ್",
    file_complaint_heading: "ಸೈಬರ್ ಅಪರಾಧ ದೂರು ಸಲ್ಲಿಸಿ",
    file_complaint_sub: "ನಿಮ್ಮ ದೂರು ಸಲ್ಲಿಸಲು ಮತ್ತು ದೂರು ಉಲ್ಲೇಖ ಸಂಖ್ಯೆಯನ್ನು ಪಡೆಯಲು ಎಲ್ಲಾ ಹಂತಗಳನ್ನು ಪೂರ್ಣಗೊಳಿಸಿ",
    step_your_details: "ನಿಮ್ಮ ವಿವರಗಳು",
    step_incident: "ಘಟನೆ ವಿವರಗಳು",
    step_evidence: "ಸಾಕ್ಷ್ಯ ಅಪ್‌ಲೋಡ್",
    step_review: "ಪರಿಶೀಲಿಸಿ ಮತ್ತು ಸಲ್ಲಿಸಿ",
    email_label: "ಇಮೇಲ್ ವಿಳಾಸ",
    send_otp_btn: "OTP ಕಳುಹಿಸಿ",
    enter_otp_label: "6-ಅಂಕಿಯ OTP ನಮೂದಿಸಿ",
    verify_otp_btn: "OTP ಪರಿಶೀಲಿಸಿ",
    resend_otp_btn: "OTP ಮತ್ತೆ ಕಳುಹಿಸಿ",
    change_email_btn: "ಇಮೇಲ್ ಬದಲಾಯಿಸಿ",
    full_name: "ಪೂರ್ಣ ಹೆಸರು",
    mobile_label: "ಮೊಬೈಲ್ ಸಂಖ್ಯೆ",
    address_label: "ವಸತಿ ವಿಳಾಸ",
    incident_date_label: "ಘಟನೆಯ ದಿನಾಂಕ",
    incident_location_label: "ಘಟನೆ ಸ್ಥಳ / ಪ್ಲಾಟ್‌ಫಾರ್ಮ್",
    desc_label: "ಘಟನೆಯ ವಿವರಣೆ",
    back_btn: "ಹಿಂದೆ",
    submit_btn: "ದೂರು ಸಲ್ಲಿಸಿ",
    track_this_case: "ಈ ಪ್ರಕರಣವನ್ನು ಟ್ರ್ಯಾಕ್ ಮಾಡಿ",
  },
};

// ── Language Manager ────────────────────────────────────────────────────────

const SUPPORTED_LANGS = Object.keys(TRANSLATIONS);
const LANG_KEY        = 'aj_lang';

let _currentLang = 'en';

/**
 * Get a translated string by key.
 * Falls back to English if key not found in current language.
 */
function lookup(key) {
  const lang = TRANSLATIONS[_currentLang] || TRANSLATIONS['en'];
  return lang[key] || TRANSLATIONS['en'][key] || key;
}

/** Translated text, with the helpline numbers the administrator has set. */
export function t(key, ...rest) {
  const value = lookup(key, ...rest);
  if (typeof value !== 'string' || !value.includes('{')) return value;
  const numbers = document.getElementById('numbers')?.dataset || {};
  return value.replace(/\{(helpline|emergency|child)\}/g, (_, name) => numbers[name] || '');
}

/** Return current language code. */
export function getLang() { return _currentLang; }

/** Return all supported language codes. */
export function getSupportedLangs() {
  return SUPPORTED_LANGS.map(code => ({
    code,
    name: TRANSLATIONS[code].lang_name,
  }));
}

/**
 * Switch language and re-render all i18n-annotated elements.
 * Persists selection to localStorage.
 */
export function setLang(langCode) {
  if (!SUPPORTED_LANGS.includes(langCode)) {
    console.warn('[i18n] Unsupported language:', langCode);
    return;
  }
  _currentLang = langCode;
  try { localStorage.setItem(LANG_KEY, langCode); } catch (_) {}
  applyTranslations();
  document.documentElement.lang = langCode;
  document.dispatchEvent(new Event('languagechange'));
}

/**
 * Apply translations to all elements with [data-i18n="key"] attribute.
 * Also updates [data-i18n-placeholder] and [data-i18n-title] attributes.
 */
export function applyTranslations() {
  // Text content
  document.querySelectorAll('[data-i18n]').forEach(el => {
    const key = el.getAttribute('data-i18n');
    const val = t(key);
    if (val && val !== key) el.textContent = val;
  });

  // Placeholder attributes
  document.querySelectorAll('[data-i18n-placeholder]').forEach(el => {
    const key = el.getAttribute('data-i18n-placeholder');
    const val = t(key);
    if (val && val !== key) el.placeholder = val;
  });

  // Title / aria-label attributes
  document.querySelectorAll('[data-i18n-title]').forEach(el => {
    const key = el.getAttribute('data-i18n-title');
    const val = t(key);
    if (val && val !== key) el.title = val;
  });

  // [data-i18n-html] — allows inline HTML (e.g. <strong> inside a notice)
  document.querySelectorAll('[data-i18n-html]').forEach(el => {
    const key = el.getAttribute('data-i18n-html');
    const val = t(key);
    if (val && val !== key) el.innerHTML = val;
  });

  // Page title (complaint form only)
  const pageTitle = t('page_title');
  if (document.getElementById('wizard')) {
    document.title = pageTitle;
  }
}

/**
 * Initialise i18n from saved preference or browser language.
 * Call once on page load.
 */
export function initI18n() {
  let saved = null;
  try { saved = localStorage.getItem(LANG_KEY); } catch (_) {}

  if (saved && SUPPORTED_LANGS.includes(saved)) {
    _currentLang = saved;
  } else {
    const browserLang = (navigator.language || 'en').split('-')[0].toLowerCase();
    _currentLang = SUPPORTED_LANGS.includes(browserLang) ? browserLang : 'en';
  }

  applyTranslations();
  renderLanguageSwitcher();
  document.documentElement.lang = _currentLang;
}

/**
 * Render the language switcher dropdown in #lang-switcher container (if present).
 */
export function renderLanguageSwitcher() {
  const container = document.getElementById('lang-switcher');
  if (!container) return;

  const select = document.createElement('select');
  select.className   = 'lang-select';
  select.title       = 'Change Language / भाषा बदलें';
  select.setAttribute('aria-label', 'Language selector');

  getSupportedLangs().forEach(({ code, name }) => {
    const opt = document.createElement('option');
    opt.value    = code;
    opt.textContent = name;
    opt.selected = code === _currentLang;
    select.appendChild(opt);
  });

  select.addEventListener('change', (e) => setLang(e.target.value));

  container.innerHTML = '';
  container.appendChild(select);
}
