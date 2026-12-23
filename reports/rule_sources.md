# Rule sources

Every rule in `configs/rules.yaml` next to the paragraph it comes from. The anchor quote is checked by `tests/test_rules.py`. The meaning (does the paragraph really say what the rule checks) was read by hand

| Rule | Name | Type | Source | Verified |
|---|---|---|---|---|
| R01 | kfs_validity_period | number | RBC-29-2 | 2026-12-22 |
| R02 | kfs_apr_shown | text | RBC-29-3 | 2026-12-22 |
| R03 | apr_matches_computed | cross_check | RBC-29-3 | 2026-12-22 |
| R04 | kfs_schedule_shown | text | RBC-29-3 | 2026-12-22 |
| R05 | schedule_matches_db | cross_check | RBC-29-3 | 2026-12-22 |
| R06 | fees_match_db | cross_check | RBC-annex1-2 | 2026-12-22 |
| R07 | third_party_charges_separate | cross_check | RBC-29-4 | 2026-12-22 |
| R08 | no_charge_outside_kfs | cross_check | RBC-29-5 | 2026-12-22 |
| R09 | penal_charges_disclosed | text | RBC-30-6 | 2026-12-22 |
| R10 | no_penal_interest | text | RBC-30-1 | 2026-12-22 |
| R11 | cooling_off_stated | number | CF-11-1 | 2026-12-22 |
| R12 | cooling_off_matches_db | cross_check | CF-11-1 | 2026-12-22 |
| R13 | grievance_officer_in_kfs | text | CF-12-2 | 2026-12-22 |
| R14 | grievance_contact_matches_db | cross_check | RBC-annex1-3 | 2026-12-22 |
| R15 | lender_named_on_kfs | cross_check | CF-9-3 | 2026-12-22 |

## R01 kfs_validity_period

- Source: RBC-29-2 (29(2)), RBC_2026-07-01, [RBI page](https://rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12942)
- Applies to: kfs, sanctioned on or after 2024-10-01
- Check: number, severity medium
- Rule: The KFS states how long the offer stays valid. At least 3 working days when the loan tenor is 7 days or more, at least 1 working day when the tenor is under 7 days
- Anchor: "shall have a validity period of at least three working days for loans having tenor of seven days or more"
- Anchor found in versions: RBC_2025-11-28, RBC_2026-04-01, RBC_2026-07-01
- Verified: 2026-12-22

Paragraph text:

> (2) The KFS shall be provided with a unique proposal number and shall have a validity period of at least three working days for loans having tenor of seven days or more, and a validity period of one working day for loans having tenor of less than seven days.
> Explanation: Validity period refers to the period available to the borrower, after being provided the KFS by the NBFC, to agree to the terms of the loan. The NBFC shall be bound by the terms of the loan indicated in the KFS, if agreed to by the borrower during the validity period.

## R02 kfs_apr_shown

- Source: RBC-29-3 (29(3)), RBC_2026-07-01, [RBI page](https://rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12942)
- Applies to: kfs, sanctioned on or after 2024-10-01
- Check: text, severity high
- Rule: The KFS shows the APR as a percentage, together with the computation sheet (loan amount, fees, net disbursed amount, total interest, APR)
- Anchor: "The KFS shall also include a computation sheet of Annual Percentage Rate (APR)"
- Anchor found in versions: RBC_2025-11-28, RBC_2026-04-01, RBC_2026-07-01
- Verified: 2026-12-22

Paragraph text:

> (3) The KFS shall also include a computation sheet of Annual Percentage Rate (APR), and the amortisation schedule of the loan over the loan tenor. APR will include all charges which are levied by the NBFC. Illustrative examples of calculation of APR and disclosure of repayment schedule for a hypothetical loan are given below:
> (i) Illustration for computation of APR for Retail and MSME loans
> Sl. No. | Parameter | Details
> 1 | Sanctioned Loan amount (in Rupees) (Sl. No. 2 of the KFS template – Part 1) | 20,000
> 2 | Loan Term (in years/ months/ days) (Sl. No.4 of the KFS template – Part 1)
> a) | No. of instalments for payment of principal, in case of non-equated periodic loans | -
> b) | Type of EPI Amount of each EPI (in Rupees) and nos. of EPIs (e.g., no. of EMIs in case of monthly instalments) (Sl. No. 5 of the KFS template – Part 1) | Monthly 970 24
> c) | No. of instalments for payment of capitalised interest, if any | -
> d) | Commencement of repayments, post sanction (Sl. No. 5 of the KFS template – Part 1) | 30 days
> 3 | Interest rate type (fixed or floating or hybrid) (Sl. No. 6 of the KFS template – Part 1) | Fixed
> 4 | Rate of Interest (Sl. No. 6 of the KFS template – Part 1) | 15 %
> 5 | Total Interest Amount to be charged during the entire tenor of the loan as per the rate prevailing on sanction date (in Rupees) | 3,274
> 6 | Fee/ Charges payable (in Rupees) Note: Where such charges cannot be determined prior to sanction, NBFCs may indicate an upper ceiling | 400
> A | Payable to th ... (cut here)

## R03 apr_matches_computed

- Source: RBC-29-3 (29(3)), RBC_2026-07-01, [RBI page](https://rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12942)
- Applies to: kfs, sanctioned on or after 2024-10-01
- Check: cross_check, severity high
- Rule: The APR printed in the KFS matches the APR we compute from the stored principal, all upfront fees and charges and the stored repayment schedule (IRR on net disbursed amount x 12, the method of RBI's own illustration)
- Tolerance: 0.05 (apr_pp, plus rounding band). RBI prints APR with 2 decimals and rounds instalments to whole rupees (969.73 shown as 970, which moves its own example from 17.07 to 17.10). 0.05 pp covers printing. on small short loans rounding instalments to rupees moves the APR more (up to 0.22 pp on our synthetic loans), so the band = APR with rupee instalments minus exact APR is added per loan
- Anchor: "APR will include all charges which are levied by the NBFC"
- Anchor found in versions: RBC_2025-11-28, RBC_2026-04-01, RBC_2026-07-01
- Verified: 2026-12-22

Paragraph text:

> (3) The KFS shall also include a computation sheet of Annual Percentage Rate (APR), and the amortisation schedule of the loan over the loan tenor. APR will include all charges which are levied by the NBFC. Illustrative examples of calculation of APR and disclosure of repayment schedule for a hypothetical loan are given below:
> (i) Illustration for computation of APR for Retail and MSME loans
> Sl. No. | Parameter | Details
> 1 | Sanctioned Loan amount (in Rupees) (Sl. No. 2 of the KFS template – Part 1) | 20,000
> 2 | Loan Term (in years/ months/ days) (Sl. No.4 of the KFS template – Part 1)
> a) | No. of instalments for payment of principal, in case of non-equated periodic loans | -
> b) | Type of EPI Amount of each EPI (in Rupees) and nos. of EPIs (e.g., no. of EMIs in case of monthly instalments) (Sl. No. 5 of the KFS template – Part 1) | Monthly 970 24
> c) | No. of instalments for payment of capitalised interest, if any | -
> d) | Commencement of repayments, post sanction (Sl. No. 5 of the KFS template – Part 1) | 30 days
> 3 | Interest rate type (fixed or floating or hybrid) (Sl. No. 6 of the KFS template – Part 1) | Fixed
> 4 | Rate of Interest (Sl. No. 6 of the KFS template – Part 1) | 15 %
> 5 | Total Interest Amount to be charged during the entire tenor of the loan as per the rate prevailing on sanction date (in Rupees) | 3,274
> 6 | Fee/ Charges payable (in Rupees) Note: Where such charges cannot be determined prior to sanction, NBFCs may indicate an upper ceiling | 400
> A | Payable to th ... (cut here)

## R04 kfs_schedule_shown

- Source: RBC-29-3 (29(3)), RBC_2026-07-01, [RBI page](https://rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12942)
- Applies to: kfs, sanctioned on or after 2024-10-01
- Check: text, severity high
- Rule: The KFS includes the repayment (amortisation) schedule for the whole tenor: one row per instalment with due date and amount
- Anchor: "and the amortisation schedule of the loan over the loan tenor"
- Anchor found in versions: RBC_2025-11-28, RBC_2026-04-01, RBC_2026-07-01
- Verified: 2026-12-22

Paragraph text:

> (3) The KFS shall also include a computation sheet of Annual Percentage Rate (APR), and the amortisation schedule of the loan over the loan tenor. APR will include all charges which are levied by the NBFC. Illustrative examples of calculation of APR and disclosure of repayment schedule for a hypothetical loan are given below:
> (i) Illustration for computation of APR for Retail and MSME loans
> Sl. No. | Parameter | Details
> 1 | Sanctioned Loan amount (in Rupees) (Sl. No. 2 of the KFS template – Part 1) | 20,000
> 2 | Loan Term (in years/ months/ days) (Sl. No.4 of the KFS template – Part 1)
> a) | No. of instalments for payment of principal, in case of non-equated periodic loans | -
> b) | Type of EPI Amount of each EPI (in Rupees) and nos. of EPIs (e.g., no. of EMIs in case of monthly instalments) (Sl. No. 5 of the KFS template – Part 1) | Monthly 970 24
> c) | No. of instalments for payment of capitalised interest, if any | -
> d) | Commencement of repayments, post sanction (Sl. No. 5 of the KFS template – Part 1) | 30 days
> 3 | Interest rate type (fixed or floating or hybrid) (Sl. No. 6 of the KFS template – Part 1) | Fixed
> 4 | Rate of Interest (Sl. No. 6 of the KFS template – Part 1) | 15 %
> 5 | Total Interest Amount to be charged during the entire tenor of the loan as per the rate prevailing on sanction date (in Rupees) | 3,274
> 6 | Fee/ Charges payable (in Rupees) Note: Where such charges cannot be determined prior to sanction, NBFCs may indicate an upper ceiling | 400
> A | Payable to th ... (cut here)

## R05 schedule_matches_db

- Source: RBC-29-3 (29(3)), RBC_2026-07-01, [RBI page](https://rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12942)
- Applies to: kfs, sanctioned on or after 2024-10-01
- Check: cross_check, severity high
- Rule: The schedule in the KFS matches the stored schedule: same number of instalments and every instalment amount equal within the tolerance
- Tolerance: 1.0 (inr). instalments are often printed rounded to whole rupees (RBI's example: 969.73 shown as 970)
- Anchor: "and the amortisation schedule of the loan over the loan tenor"
- Anchor found in versions: RBC_2025-11-28, RBC_2026-04-01, RBC_2026-07-01
- Verified: 2026-12-22

Paragraph text:

> (3) The KFS shall also include a computation sheet of Annual Percentage Rate (APR), and the amortisation schedule of the loan over the loan tenor. APR will include all charges which are levied by the NBFC. Illustrative examples of calculation of APR and disclosure of repayment schedule for a hypothetical loan are given below:
> (i) Illustration for computation of APR for Retail and MSME loans
> Sl. No. | Parameter | Details
> 1 | Sanctioned Loan amount (in Rupees) (Sl. No. 2 of the KFS template – Part 1) | 20,000
> 2 | Loan Term (in years/ months/ days) (Sl. No.4 of the KFS template – Part 1)
> a) | No. of instalments for payment of principal, in case of non-equated periodic loans | -
> b) | Type of EPI Amount of each EPI (in Rupees) and nos. of EPIs (e.g., no. of EMIs in case of monthly instalments) (Sl. No. 5 of the KFS template – Part 1) | Monthly 970 24
> c) | No. of instalments for payment of capitalised interest, if any | -
> d) | Commencement of repayments, post sanction (Sl. No. 5 of the KFS template – Part 1) | 30 days
> 3 | Interest rate type (fixed or floating or hybrid) (Sl. No. 6 of the KFS template – Part 1) | Fixed
> 4 | Rate of Interest (Sl. No. 6 of the KFS template – Part 1) | 15 %
> 5 | Total Interest Amount to be charged during the entire tenor of the loan as per the rate prevailing on sanction date (in Rupees) | 3,274
> 6 | Fee/ Charges payable (in Rupees) Note: Where such charges cannot be determined prior to sanction, NBFCs may indicate an upper ceiling | 400
> A | Payable to th ... (cut here)

## R06 fees_match_db

- Source: RBC-annex1-2 (annex1), RBC_2026-07-01, [RBI page](https://rbidocs.rbi.org.in/rdocs/content/pdfs/362MD29092026_AN1.pdf)
- Applies to: kfs, sanctioned on or after 2024-10-01
- Check: cross_check, severity high
- Rule: The processing fee and every other fee or charge listed in the KFS (part 1, row 8) matches the stored amount, and the KFS lists no charge the loan record does not have
- Tolerance: 1.0 (inr). fees may be printed rounded to whole rupees. the KFS may show fees net of GST, the extractor must say which
- Anchor: "Fee/ Charges (An NBFC may disclose the amount net of any taxes such as GST)"
- Anchor found in versions: RBC_2026-07-01
- Verified: 2026-12-22

Paragraph text:

> Part 1 (Interest rate and fees / charges)
> | 1 | Loan proposal/ account No. | Type of Loan |
> | 2 | Sanctioned Loan amount (in Rupees) |
> | 3 | Disbursal schedule (i) Disbursement in stages or 100% upfront. (ii) If it is stage wise, mention the clause of loan agreement having relevant details |
> | 4 | Loan term (year/months/days) |
> | 5 | Instalment details |
> | Type of instalments | Number of EPIs | EPI (₹) | Commencement of repayment, post sanction |
> | 6 | Interest rate (%) and type (fixed or floating or hybrid) |
> | 7 | Additional Information in case of Floating rate of interest |
> | Referen ce Benchm ark | Benchm ark rate (%) (B) | Spread (%) (S) | Final rate (%) R = (B) + (S) | Reset periodicity* (Months) | Impact of change in the reference benchmark (for 25 bps change in 'R', change in:) |
> | B | S | EPI (₹) | No. of EPIs |
> | 8 | Fee/ Charges (An NBFC may disclose the amount net of any taxes such as GST) |
> | Payable to the NBFC (A) | Payable to a third party through the NBFC (B) |
> | One-time/ Recurring | Amount (in ₹) or Percentag e (%) as | applicable | Amount (in ₹) or Percentag e (%) as | One- time/Rec urring | Amount (in ₹) or Percentag e (%) as applicable (Mention frequency, where recurring) |
> | (i) | Processing fees | (Mention frequency, where recurring) |
> | (ii) | Insurance charges |
> | (iii) | Valuation fees |
> | (iv) | Any other (please specify) |
> | 9 | Annual Percentage Rate (APR) (%) (Please refer to the illustration in sub- paragraph (3) of paragraph 29 of these direct ... (cut here)

## R07 third_party_charges_separate

- Source: RBC-29-4 (29(4)), RBC_2026-07-01, [RBI page](https://rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12942)
- Applies to: kfs, sanctioned on or after 2024-10-01
- Check: cross_check, severity medium
- Rule: Charges collected for third parties (insurance, legal, stamp duty and similar) are shown separately from the NBFC's own fees (KFS part 1, row 8B)
- Anchor: "shall also form part of the APR and shall be disclosed separately"
- Anchor found in versions: RBC_2025-11-28, RBC_2026-04-01, RBC_2026-07-01
- Verified: 2026-12-22

Paragraph text:

> (4) Charges recovered from the borrowers by an NBFC on behalf of third-party service providers on actual basis, such as insurance charges, legal charges etc., shall also form part of the APR and shall be disclosed separately. In all cases wherever the NBFC is involved in recovering such charges, the receipts and related documents shall be provided to the borrower for each payment, within a reasonable time.

## R08 no_charge_outside_kfs

- Source: RBC-29-5 (29(5)), RBC_2026-07-01, [RBI page](https://rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12942)
- Applies to: kfs, sanctioned on or after 2024-10-01
- Check: cross_check, severity high
- Rule: Every charge stored for the loan appears in the KFS. A stored charge missing from the KFS is a violation (the borrower is charged something the KFS never mentioned)
- Anchor: "Any fees, charges, etc. which are not mentioned in the KFS cannot be charged by the NBFC to the borrower"
- Anchor found in versions: RBC_2025-11-28, RBC_2026-04-01, RBC_2026-07-01
- Verified: 2026-12-22

Paragraph text:

> (5) Any fees, charges, etc. which are not mentioned in the KFS cannot be charged by the NBFC to the borrower at any stage during the term of the loan without explicit consent of the borrower.

## R09 penal_charges_disclosed

- Source: RBC-30-6 (30(6)), RBC_2026-07-01, [RBI page](https://rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12942)
- Applies to: kfs, loan_agreement, sanctioned on or after 2024-04-01
- Check: text, severity high
- Rule: The document states the amount (or rate) of penal charges and what they are charged for. Only pointing to a schedule on the website is not enough
- Anchor: "The quantum and reason for penal charges shall be clearly disclosed by the NBFC to the customers upfront"
- Anchor found in versions: RBC_2025-11-28, RBC_2026-04-01, RBC_2026-07-01
- Verified: 2026-12-22

Paragraph text:

> (6) The quantum and reason for penal charges shall be clearly disclosed by the NBFC to the customers upfront in the loan agreement and Most Important Terms & Conditions/ Key Fact Statement as applicable, in addition to being displayed on the NBFC’s website under Interest rates and Service Charges. Providing a reference to the schedule of penal charges displayed on the website of the NBFC in the sanction letter and loan agreement shall not suffice.

## R10 no_penal_interest

- Source: RBC-30-1 (30(1)), RBC_2026-07-01, [RBI page](https://rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12942)
- Applies to: kfs, loan_agreement, sanctioned on or after 2024-04-01
- Check: text, severity high
- Rule: Penalty for default or other breach is a fixed penal charge, not extra interest added to the loan rate (for example "2% p.a. additional interest on overdue amount" is a violation), and no interest is charged on penal charges
- Anchor: "shall not be levied in the form of ‘penal interest’ that is added to the rate of interest"
- Anchor found in versions: RBC_2025-11-28, RBC_2026-04-01, RBC_2026-07-01
- Verified: 2026-12-22

Paragraph text:

> (1) Penalty, if charged, for non-compliance of material terms and conditions of loan contract by the borrower shall be treated as ‘penal charges’ and shall not be levied in the form of ‘penal interest’ that is added to the rate of interest charged on the advances. There shall be no capitalisation of penal charges, i.e., no further interest computed on such charges. However, this will not affect the normal procedures for compounding of interest in the loan account. Therefore, the NBFC may charge interest on unpaid interest (including on unpaid EMI) at the contracted rate of interest till the date of remediation, and not at the penal rate of interest.
> Notes:
> (i) The material terms and conditions shall be defined, if not already done, as per the credit policy of the NBFC and they may vary from one category of loan to another, and also, from lender to lender based on their own assessment.
> (ii) Default in repayment by the borrower is also a type of non-compliance of material terms and conditions of loan repayment contract by the borrower and penalty, if charged, for such default shall only be levied in the form of penal charges and not penal interest. Such penal charges shall be reasonable and levied by the lenders only on the amount under default in a non-discriminatory manner as per their Board approved policy. Further, it shall be ensured that there is no capitalization of the penal charges i.e., no further interest computed on such charges.
> (iii) Additional / fresh penal charg ... (cut here)

## R11 cooling_off_stated

- Source: CF-11-1 (11(1)), CF_2026-07-15, [RBI page](https://rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12957)
- Applies to: kfs, digital loans only
- Check: number, severity high
- Rule: For a digital loan the KFS states the cooling-off (look-up) period during which the borrower can exit by paying principal and proportionate APR without penalty, and the period is at least 1 day
- Anchor: "subject to the period so determined not being less than one day"
- Anchor found in versions: CF_2025-11-28, CF_2026-02-13, CF_2026-04-01, CF_2026-07-01, CF_2026-07-15
- Verified: 2026-12-22

Paragraph text:

> (1) The borrower shall be given an explicit option to exit a digital loan by paying the principal and the proportionate APR without any penalty during an initial “cooling-off period”. The cooling off period shall be determined by the NBFC in terms of their credit policy, subject to the period so determined not being less than one day. For borrower continuing with the loan even after cooling-off period, pre-payment shall continue to be allowed as per Reserve Bank of India (Non-Banking Financial Companies- Responsible Business Conduct) Directions, 2025.

## R12 cooling_off_matches_db

- Source: CF-11-1 (11(1)), CF_2026-07-15, [RBI page](https://rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12957)
- Applies to: kfs, digital loans only
- Check: cross_check, severity medium
- Rule: The cooling-off period in the KFS is the one set for the product in the lender's policy (products.cooling_off_days)
- Tolerance: 0.0 (days). a whole number of days, any difference means the borrower is told the wrong period
- Anchor: "The cooling off period shall be determined by the NBFC in terms of their credit policy"
- Anchor found in versions: CF_2025-11-28, CF_2026-02-13, CF_2026-04-01, CF_2026-07-01, CF_2026-07-15
- Verified: 2026-12-22

Paragraph text:

> (1) The borrower shall be given an explicit option to exit a digital loan by paying the principal and the proportionate APR without any penalty during an initial “cooling-off period”. The cooling off period shall be determined by the NBFC in terms of their credit policy, subject to the period so determined not being less than one day. For borrower continuing with the loan even after cooling-off period, pre-payment shall continue to be allowed as per Reserve Bank of India (Non-Banking Financial Companies- Responsible Business Conduct) Directions, 2025.

## R13 grievance_officer_in_kfs

- Source: CF-12-2 (12(2)), CF_2026-07-15, [RBI page](https://rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12957)
- Applies to: kfs, digital loans only
- Check: text, severity high
- Rule: For a digital loan the KFS gives the nodal grievance redressal officer's contact details (at least a phone number and an email id)
- Anchor: "Contact details of the nodal grievance redressal officers shall be prominently displayed"
- Anchor found in versions: CF_2025-11-28, CF_2026-02-13, CF_2026-04-01, CF_2026-07-01, CF_2026-07-15
- Verified: 2026-12-22

Paragraph text:

> (2) Contact details of the nodal grievance redressal officers shall be prominently displayed on the websites of the NBFC, its LSP and on the DLA, as well as in the KFS provided to the borrower.

## R14 grievance_contact_matches_db

- Source: RBC-annex1-3 (annex1), RBC_2026-07-01, [RBI page](https://rbidocs.rbi.org.in/rdocs/content/pdfs/362MD29092026_AN1.pdf)
- Applies to: kfs, sanctioned on or after 2024-10-01
- Check: cross_check, severity medium
- Rule: The grievance officer's phone number and email id in the KFS (part 2, row 3) are the lender's stored ones
- Tolerance: 0.0 (exact). compared after cleanup only (phone: digits, email: lower case). a wrong digit means a dead contact
- Anchor: "Phone number and email id of the nodal grievance redressal officer"
- Anchor found in versions: RBC_2026-07-01
- Verified: 2026-12-22

Paragraph text:

> Part 2 (Other qualitative information)
> | 1 | of Loan agreement relating to engagement of recovery agents | Clause |
> | 2 | Clause of Loan agreement which details redressal mechanism | grievance |
> | 3 | Phone number and email id of the nodal grievance redressal officer (An NBFC may furnish generic email id, provided a response is made within 1 working day) |
> | 4 | Whether the loan is, or in future, subject to to other REs or securitisation (Yes/ | transfer No) |
> | 5 | In case of lending under collaborative lending arrangements (e.g., co- lending / outsourcing), following additional details may be furnished: |
> | Name of the originating RE, along with its funding proportion | Name of the partner RE along with its proportion of funding | Blended rate of interest |
> | 6 | In case of digital loans, following specific disclosures may be furnished: |
> | (i) Cooling off / look-up period, in terms of the RE's board approved policy, during which borrower shall not be charged any penalty on prepayment of loan |
> | (ii) Details of LSP acting as recovery authorized to approach the borrower | agent and |

## R15 lender_named_on_kfs

- Source: CF-9-3 (9(3)), CF_2026-07-15, [RBI page](https://rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12957)
- Applies to: kfs, digital loans only
- Check: cross_check, severity high
- Rule: A digital loan's KFS is issued in the name of the NBFC that lends (the stored lender), not only under the app or LSP brand
- Anchor: "digitally signed documents (on the letter head of the NBFC) viz., KFS"
- Anchor found in versions: CF_2025-11-28, CF_2026-02-13, CF_2026-04-01, CF_2026-07-01, CF_2026-07-15
- Verified: 2026-12-22

Paragraph text:

> (3) An NBFC shall ensure that digitally signed documents (on the letter head of the NBFC) viz., KFS, summary of loan product, sanction letter, terms and conditions, account statements, privacy policies of the NBFC / LSP with respect to storage and usage of borrowers’ data, etc. shall automatically flow to the borrower on the registered and verified email / SMS upon execution of the loan contract / transactions.
> Note: Digitally signed documents shall be in compliance with the provisions of the Information Technology Act, 2000, as amended from time to time.
