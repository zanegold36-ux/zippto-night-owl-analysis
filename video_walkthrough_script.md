# Video walkthrough script (about 4–5 minutes)

## 0:00–0:25 | Business question

“Zippto ne chaar cities mein raat 12 se subah 4 baje tak delivery shuru ki, aur randomly aadhe users ke liye delivery fee waive ki. Sawal hai: kya raat ki demand profitable habit banati hai, ya cash burn karti hai? Maine cleaned delivered orders aur diye gaye cost sheets se yeh check kiya.”

## 0:25–1:10 | Data cleaning

“Raw data mein 340,249 order rows the. Maine city spellings ko Bengaluru, Mumbai, Gurugram aur Hyderabad mein standardize kiya. Z par khatam hone wale legacy timestamps UTC the, unhe IST mein convert kiya; app ke bina-timezone timestamps ko IST maana. Yeh zaroori tha kyunki night window local time mein define hai. Normalization ke baad order ID par 3,702 duplicate rows hataaye, test orders exclude kiye, aur order metrics ke liye sirf delivered orders rakhe. Refund IDs ke end mein -R suffix tha; use hata ke negative refund ko original delivered order se link kiya. Final cleaned delivered orders 316,981 hain.”

## 1:10–1:55 | Contribution margin

“Cost sheet ke mutabik goods ka contribution 22 percent hai—GMV se discounts aur linked refunds ghata kar—aur phir delivery fee add hoti hai. Iske baad order ke hour ka rider cost aur INR 7 packaging ghataate hain. Night ke liye launch se last observed date tak har night-enabled store ka INR 2,300 fixed cost bhi ghataaya, chahe us store-night par order na ho. Is calculation ke baad night margin INR -25.62 per order hai, jabki day margin INR 94.88 hai. City aur hour-band breakdown report mein hai.”

## 1:55–2:40 | Customer aur service outcomes

“Night orders ka on-time rate 80.31 percent hai, aur night repeat rate 85.72 percent. Answer table mein saare 12 business questions aur har answer ki SQL query hai. Jaise Q2 cities ko net GMV ke hisaab se rank karta hai aur Q7 sabse kamzor night-margin city dikhata hai.”

## 2:40–3:35 | Experiment result

“Free delivery aur control ko assigned customer ke basis par compare kiya—un users ko bhi include kiya jinhone zero night orders kiye. Night conversion ka treatment difference +0.0035 hai; 95 percent confidence interval -0.0043 se +0.0114 tak hai, p-value 0.377. Night order frequency per assigned user +0.0966 orders badli. Order-weighted AOV ka difference INR +0.99, aur fully loaded margin per assigned user ka difference INR -19.64 hai. Report mein confidence intervals, randomization checks aur weekly results hain. Yeh intention-to-treat estimate hai—har observed difference ko pakka causal result nahi keh rahe.”

## 3:35–4:15 | Novelty, bonus aur dashboard

“Free-delivery lift week 1 mein +36.57% se week 8 mein -0.03% tak aayi—yeh novelty fade hone ka signal ho sakta hai, lekin sirf aath weekly aggregates hain, isliye is trend ko definitive causal test nahi keh sakte. Dashboard mein city, hour band, week aur experiment group filters aur order-level drill-down hai. Bonus mein night users ke daytime orders compare kiye; yeh descriptive association hai, causal result nahi. Four-week forecast sirf aath complete weeks par based hai, isliye range uncertain hai. Ask the Data box common questions ke liye safe rule-based responses deta hai.”

## 4:15–4:45 | Risks aur AI judgment

“Main risks hain short eight-week post-launch window, fixed store-cost allocation ki assumption, aur yeh uncertainty ki experiment effect aage bhi rahega ya nahi. AI ne code aur explanations draft karne mein madad ki, lekin maine important counts raw data aur SQL se verify kiye. AI ki ek galti thi refund ko exact refund ID se join karna; data dekhne par -R suffix mila, use remove karke sahi order links validate kiye. Isliye recommendation sirf order growth nahi, unit economics aur uncertainty dono dekh kar hai.”

## Video ke liye quick answer reference

- Q1 cleaned delivered orders: 316,981
- Q3 night order share: 16.89%
- Q6 contribution margin: Night: INR -25.62 (n=29,343); Day: INR 94.88 (n=144,383)
- Q7 weakest night city: Hyderabad: INR -56.49 per night order
- Q8 night repeat rate: 85.72% (7,687/8,968 night customers)
- Q12 assigned-user experiment rate: Free delivery 0.7467; control 0.6501 night orders/assigned user; lift +14.85%. Experiment effect and uncertainty are in experiment_metrics.csv.
