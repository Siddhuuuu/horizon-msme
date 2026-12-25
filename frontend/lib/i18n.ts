import type { LanguageCode } from "./types";

export const OWNER_COPY: Record<
  LanguageCode,
  {
    greeting: string;
    subtitle: string;
    tabs: { home: string; loan: string; vault: string; ai: string };
    cashInBank: string;
    moneyOwed: string;
    overdueTag: string;
    whoToCallFirst: string;
    callFirstNote: string;
    dipBannerTitle: string;
    dipBannerSub: string;
    askAiBtn: string;
    loanTitle: string;
    loanAmount: string;
    interestRate: string;
    tenure: string;
    newEmi: string;
    existingEmi: string;
    monthlyLeftover: string;
    vaultTitle: string;
    sharedLabel: string;
    whatBankSees: string;
    offerReceived: string;
    aiTitle: string;
    aiPlaceholder: string;
    tapToSpeak: string;
    quickChips: string[];
  }
> = {
  en: {
    greeting: "Namaste, Mr. Kulkarni",
    subtitle: "Shree Ganesh Polymers • Chakan, Pune",
    tabs: { home: "Today", loan: "Loan", vault: "Share Vault", ai: "Ask AI" },
    cashInBank: "Cash in Bank",
    moneyOwed: "Money Owed to You",
    overdueTag: "Overdue",
    whoToCallFirst: "Who to Call First",
    callFirstNote: "Customers ranked by longest unpaid bills",
    dipBannerTitle: "Why did June–July sales dip?",
    dipBannerSub: "See plain explanation ready for the bank",
    askAiBtn: "Explain",
    loanTitle: "Machinery Loan Check",
    loanAmount: "Loan Amount",
    interestRate: "Interest Rate",
    tenure: "Repayment Tenure",
    newEmi: "Monthly EMI",
    existingEmi: "Existing Loan EMI",
    monthlyLeftover: "Spare Cash Left / Mo",
    vaultTitle: "Bank Sharing Vault",
    sharedLabel: "Shared with Bank",
    whatBankSees: "What does this tell the bank about me?",
    offerReceived: "Bank Offer Received",
    aiTitle: "Ask Horizon AI",
    aiPlaceholder: "Ask in English, हिंदी, or मराठी...",
    tapToSpeak: "Speak in Marathi / Hindi / English",
    quickChips: [
      "Who owes me money, and who should I call first?",
      "Can I afford a ₹45 lakh machine loan?",
      "Why did sales drop in June and July? What do I tell the bank?",
      "What should I share with the lender, and what does it say about me?",
    ],
  },
  hi: {
    greeting: "नमस्ते, कुलकर्णी जी",
    subtitle: "श्री गणेश पॉलिमर्स • चाकण, पुणे",
    tabs: { home: "आज", loan: "लोन", vault: "शेयर वॉल्ट", ai: "AI पूछें" },
    cashInBank: "बैंक बैलेंस",
    moneyOwed: "बाकी वसूली",
    overdueTag: "लेट पेमेंट",
    whoToCallFirst: "सबसे पहले किसे कॉल करें",
    callFirstNote: "सबसे पुराने लेट पेमेंट के हिसाब से लिस्ट",
    dipBannerTitle: "जून–जुलाई में काम क्यों मंदा था?",
    dipBannerSub: "बैंक को बताने वाला सीधा जवाब देखें",
    askAiBtn: "समझें",
    loanTitle: "मशीन लोन हिसाब",
    loanAmount: "लोन अमाउंट",
    interestRate: "ब्याज दर",
    tenure: "समय (महीने)",
    newEmi: "महीने की किस्त",
    existingEmi: "चालू लोन किस्त",
    monthlyLeftover: "हर महीने बची रकम",
    vaultTitle: "बैंक शेयरिंग वॉल्ट",
    sharedLabel: "बैंक से साझा",
    whatBankSees: "यह खोलने पर बैंक को क्या दिखेगा?",
    offerReceived: "बैंक से लोन ऑफर आया है",
    aiTitle: "Horizon AI से पूछें",
    aiPlaceholder: "हिंदी, मराठी या English में पूछें...",
    tapToSpeak: "माइक दबाकर हिंदी / मराठी में बोलें",
    quickChips: [
      "किससे बाकी वसूली लेनी है, और सबसे पहले किसे कॉल करूँ?",
      "क्या ₹45 लाख का मशीन लोन ठीक रहेगा? महीने की किस्त क्या होगी?",
      "जून-जुलाई में बिक्री कम क्यों हुई थी? बैंक को क्या बोलूँ?",
      "बैंक के साथ अभी क्या शेयर करूँ और उससे क्या असर पड़ेगा?",
    ],
  },
  mr: {
    greeting: "नमस्कार, कुलकर्णी साहेब",
    subtitle: "श्री गणेश पॉलिमर्स • चाकण, पुणे",
    tabs: { home: "आज", loan: "कर्ज", vault: "शेअर व्हॉल्ट", ai: "AI विचारा" },
    cashInBank: "बँकेत शिल्लक",
    moneyOwed: "येणे बाकी",
    overdueTag: "थकबाकी",
    whoToCallFirst: "आधी कोणाला फोन करायचा",
    callFirstNote: "सगळ्यात जुन्या थकबाकीनुसार यादी",
    dipBannerTitle: "जून–जुलैमध्ये माल का कमी गेला?",
    dipBannerSub: "बँकेला सांगण्यासाठी सोपे उत्तर पहा",
    askAiBtn: "पहा",
    loanTitle: "मशीन कर्ज हिशोब",
    loanAmount: "कर्ज रक्कम",
    interestRate: "व्याज दर",
    tenure: "मुदत (महिने)",
    newEmi: "महिन्याचा हप्ता",
    existingEmi: "सध्याचा हप्ता",
    monthlyLeftover: "दरमहा उरलेला नफा",
    vaultTitle: "बँक शेअरिंग व्हॉल्ट",
    sharedLabel: "बँकेसोबत शेअर",
    whatBankSees: "हे शेअर केल्यास बँकेला माझ्याबद्दल काय दिसेल?",
    offerReceived: "बँकेकडून लोन ऑफर आली आहे",
    aiTitle: "Horizon AI ला विचारा",
    aiPlaceholder: "मराठी, हिंदी किंवा English मध्ये विचारा...",
    tapToSpeak: "माइक दाबून मराठी / हिंदीत बोला",
    quickChips: [
      "कोणाकडून येणे बाकी आहे, आणि सर्वात आधी कोणाला फोन करू?",
      "₹45 लाखांचे मशीन कर्ज परवडेल का? महिन्याचा हप्ता किती येईल?",
      "जून-जुलैमध्ये ऑर्डर का कमी झाल्या होत्या? बँकेला काय सांगू?",
      "बँकेला आत्ता कोणती माहिती शेअर करू आणि त्यातून काय दिसेल?",
    ],
  },
};
