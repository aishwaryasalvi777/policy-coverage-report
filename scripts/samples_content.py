"""Text for the synthetic sample documents. Everything here is fictional and labelled as such."""

SYNTHETIC_BANNER = "SYNTHETIC SAMPLE — NOT A REAL INSURANCE POLICY. Fictional insurer and policyholder, written for the Policy Coverage Report prototype."

SYNTHETIC_POLICY_HTML = f"""
<p class="banner">{SYNTHETIC_BANNER}</p>
<h1>Harborline Mutual Renters Policy HR-1</h1>
<p>Harborline Mutual Insurance Company (fictional)</p>

<h2>Declarations</h2>
<p>Named insured: Sam Rivera (fictional). Residence premises: Apartment 4B, 12 Example Street, Springfield.</p>
<p>Policy period: 12:01 a.m. January 1, 2026 to 12:01 a.m. January 1, 2027.</p>
<p>Coverage C, Personal Property: limit of liability $20,000.</p>
<p>Coverage D, Loss of Use: limit of liability $6,000.</p>
<p>Coverage E, Personal Liability: $100,000 each occurrence.</p>
<p>Coverage F, Medical Payments to Others: $1,000 each person.</p>
<p>Deductible: a deductible of $500 applies to each covered loss under Coverage C.</p>

<h2>Section 1. Definitions</h2>
<p>"You" and "your" mean the named insured shown in the Declarations and the spouse of the named insured if a resident of the same household.</p>
<p>"Insured" means you and residents of your household who are your relatives, or other persons under the age of 21 who are in the care of you or a resident relative.</p>
<p>A roommate who is not related to you is not an insured under this policy, and property owned by such a roommate is not covered.</p>
<p>"Business" means any full-time, part-time or occasional activity engaged in for money or other compensation.</p>

<h2>Section 2. Coverage C, Personal Property</h2>
<p>We cover personal property owned or used by an insured while it is anywhere in the world, against direct physical loss caused by the perils named below.</p>
<p>Perils insured against: fire or lightning; smoke; windstorm or hail; theft; vandalism or malicious mischief; and sudden and accidental discharge of water or steam from within a plumbing, heating or air conditioning system or from a household appliance.</p>
<p>Property stolen from an unattended motor vehicle is covered only if the vehicle was locked and there are visible marks of forced entry.</p>
<p>We pay the cost to repair or replace damaged property with property of like kind and quality, without deduction for depreciation, after the property is actually repaired or replaced.</p>

<h3>Special limits of liability</h3>
<p>The following special limits apply to each loss and do not increase the Coverage C limit:</p>
<p>a. $200 on money, bank notes, coins and gift cards.</p>
<p>b. $1,500 in total for loss by theft of jewelry, watches, furs and precious stones.</p>
<p>c. $2,500 on property used primarily for business while on the residence premises.</p>
<p>d. $250 on property used primarily for business while away from the residence premises.</p>
<p>e. $3,000 in total on laptops, tablets, cameras and other portable electronic equipment.</p>

<h2>Section 3. Coverage D, Loss of Use</h2>
<p>If a loss covered under Coverage C makes the residence premises unfit to live in, we pay the necessary increase in living expenses you incur so that your household can maintain its normal standard of living, up to $6,000.</p>

<h2>Section 4. Exclusions to Coverage C and D</h2>
<p>We do not cover loss caused directly or indirectly by any of the following, regardless of any other cause contributing to the loss:</p>
<p>1. Flood, surface water, waves, tidal water, or overflow of a body of water, whether or not driven by wind.</p>
<p>2. Earth movement, including earthquake, landslide, mudflow, sinkhole and volcanic eruption.</p>
<p>3. Water which backs up through sewers or drains, or which overflows from a sump pump.</p>
<p>4. Continuous or repeated seepage or leakage of water or steam over a period of weeks, months or years.</p>
<p>5. Mold, fungus or wet rot. However, we do cover mold that results from a covered sudden and accidental discharge of water, up to $2,000.</p>
<p>6. Wear and tear, deterioration, mechanical breakdown, or any quality in property that causes it to damage or destroy itself.</p>
<p>7. Birds, insects, rodents or other vermin.</p>
<p>8. Any loss arising out of an act committed by or at the direction of an insured with the intent to cause a loss.</p>
<p>9. Motor vehicles, including their parts and equipment, other than vehicles used to service the residence premises.</p>

<h2>Section 5. Coverage E, Personal Liability, and Coverage F, Medical Payments</h2>
<p>If a claim is made or a suit is brought against an insured for damages because of bodily injury or property damage caused by an occurrence, we will pay up to our limit of liability for the damages for which the insured is legally liable.</p>
<p>We will pay the necessary medical expenses incurred within three years from the date of an accident causing bodily injury to a person on the residence premises with the permission of an insured, up to $1,000 each person.</p>
<p>Coverage E and Coverage F do not apply to bodily injury or property damage arising out of the business activities of an insured.</p>
<p>Coverage E and Coverage F do not apply to bodily injury or property damage arising out of the ownership, maintenance or use of a motor vehicle.</p>

<h2>Section 6. Conditions</h2>
<p>Duties after loss. In case of a loss you must give prompt notice to us, and in case of theft you must also notify the police within 72 hours of discovering the theft.</p>
<p>You must prepare an inventory of damaged personal property showing the quantity, description and actual value of each item, and show the damaged property to us as often as we reasonably require.</p>
<p>Suit against us. No action can be brought against us unless it is started within one year after the date of loss.</p>
<p>Concealment or fraud. This entire policy is void if, whether before or after a loss, an insured has intentionally concealed or misrepresented any material fact or circumstance.</p>
<p>Cancellation. We may cancel this policy for any reason by mailing you notice at least 30 days before the date cancellation takes effect.</p>
<p class="banner">{SYNTHETIC_BANNER}</p>
"""

# Answer key for the synthetic policy: (kind, topic, phrase that must appear in the quote).
# Used by tests/test_golden.py to measure extraction recall against cached output.
SYNTHETIC_ANSWER_KEY = [
    ("coverage", "personal_property", "personal property owned or used by an insured"),
    ("coverage", "theft", "theft"),
    ("coverage", "water_sudden", "sudden and accidental discharge of water"),
    ("coverage", "loss_of_use", "unfit to live in"),
    ("coverage", "liability", "legally liable"),
    ("coverage", "medical_payments", "medical expenses"),
    ("limit", "deductible", "$500"),
    ("limit", "high_value_items", "jewelry, watches, furs"),
    ("limit", "business_property", "used primarily for business"),
    ("limit", "electronics", "portable electronic equipment"),
    ("condition", "theft_from_vehicle", "unattended motor vehicle"),
    ("definition", "roommate_property", "roommate"),
    ("exclusion", "flood", "flood, surface water"),
    ("exclusion", "earthquake", "earthquake"),
    ("exclusion", "sewer_backup", "backs up through sewers"),
    ("exclusion", "water_gradual", "continuous or repeated seepage"),
    ("exclusion", "mold", "mold, fungus or wet rot"),
    ("exclusion", "wear_and_tear", "wear and tear"),
    ("exclusion", "pests", "insects, rodents"),
    ("exclusion", "intentional_acts", "intent to cause a loss"),
    ("condition", "claims_process", "within 72 hours"),
    ("condition", "claims_process", "within one year"),
    ("condition", "other", "concealed or misrepresented"),
]
# Deliberately absent from the synthetic policy, so the report must list them as "not mentioned":
SYNTHETIC_EXPECTED_GAPS = {"pets_dog_bite", "short_term_rental"}

MENU_HTML = """
<h1>The Copper Kettle Diner</h1>
<p>Breakfast served all day. Prices include tax.</p>
<h2>Breakfast</h2>
<p>Two eggs any style, toast and home fries — 9.50</p>
<p>Buttermilk pancakes with maple syrup — 8.75</p>
<p>Spinach and feta omelette — 11.25</p>
<h2>Lunch</h2>
<p>Grilled cheese with tomato soup — 10.50</p>
<p>Turkey club sandwich with fries — 13.00</p>
<p>Garden salad, house vinaigrette — 8.00</p>
<h2>Drinks</h2>
<p>Coffee, free refills — 2.50. Fresh orange juice — 4.00. Milkshakes — 6.00</p>
<p>Ask your server about today's pie.</p>
"""

FLYER_HTML = """
<p class="banner">SYNTHETIC SAMPLE — fictional marketing flyer, not a policy.</p>
<h1>Brightside Renters Insurance — protect your stuff for $9 a month!</h1>
<p>Moving into a new apartment? Get a renters insurance quote in 90 seconds.</p>
<h2>Why renters love Brightside</h2>
<p>Coverage for your belongings, liability protection, and help with hotel bills if your place becomes unlivable.</p>
<p>Choose your deductible: $250, $500 or $1,000. A lower premium with a higher deductible!</p>
<p>File a claim from the app, any time. Most claims are paid within days.</p>
<p>Add-ons available for jewelry, electronics and water backup.</p>
<h2>Get started</h2>
<p>Scan the code or visit our website to see your price. Terms, conditions and exclusions apply; see the policy for full details.</p>
"""
