"""The fixed codebook: every field is tied to ONE research question and has a
closed list of allowed values. The LLM may only choose from these lists."""

RESEARCH_QUESTIONS = {
    "Q1": "What do customers expect once a booking is complete?",
    "Q2": "How do they decide a home service is needed, and when?",
    "Q3": "Who or what do they turn to when they need the same or a different service?",
    "Q4": "Why did / didn't they book again, in their own words?",
    "Q5": "What do they do outside the app (local providers, neighbours, family, WhatsApp)?",
    "Q6": "What separates customers who return from those who do not?",
    "Q7": "How do patterns differ by category, city, household type and discovery channel?",
    "Q8": "What unmet needs emerge consistently?",
}

CODEBOOK = {
    "post_booking_expectation": {
        "rq": "Q1",
        "desc": "What the customer expects AFTER the booking/job is done.",
        "values": ["none_stated", "quality_as_promised", "price_as_quoted",
                   "punctual_and_reliable", "clean_and_tidy_work",
                   "rework_or_warranty_honoured", "fast_issue_resolution",
                   "same_professional_next_time", "followup_or_aftercare",
                   "safety_and_trust", "other"]},
    "need_trigger": {
        "rq": "Q2",
        "desc": "What made the customer decide a service was needed.",
        "values": ["unclear", "breakdown_urgent", "seasonal_prep", "move_in_or_out",
                   "festival_or_event", "scheduled_maintenance", "beauty_occasion",
                   "routine_cleaning", "daily_chore_gap", "recommended_by_someone",
                   "other"]},
    "turn_to_next": {
        "rq": "Q3",
        "desc": "Who/what the customer turns to for the next (same or different) need.",
        "values": ["unclear", "urban_company_app", "local_provider",
                   "neighbour_or_society", "family_or_friend", "whatsapp_group",
                   "other_app_or_marketplace", "brand_service_centre",
                   "google_search", "do_it_myself", "other"]},
    "rebook_driver": {
        "rq": "Q4",
        "desc": "The stated reason the customer DID or WOULD book again.",
        "values": ["none", "consistent_quality", "trusted_professional",
                   "convenience", "warranty_and_support", "offers_and_discounts",
                   "reliability_and_timeliness", "no_better_alternative", "other"]},
    "drop_trigger": {
        "rq": "Q4",
        "desc": "The stated reason the customer did NOT or would NOT book again.",
        "values": ["none", "price_hike_or_surcharge", "professional_quality_inconsistent",
                   "late_or_no_show", "cancelled_by_professional",
                   "rework_not_resolved", "poor_support", "damage_or_safety_concern",
                   "upsell_pressure", "slot_unavailable", "local_is_cheaper",
                   "trust_in_professional", "app_or_payment_issue", "other"]},
    "outside_app_channel": {
        "rq": "Q5",
        "desc": "What the customer does or uses OUTSIDE the app for this need.",
        "values": ["none", "calls_local_provider", "asks_neighbour",
                   "family_recommendation", "whatsapp_or_society_group",
                   "deals_directly_with_professional", "other_marketplace",
                   "brand_service"]},
    "rebook_status": {
        "rq": "Q6",
        "desc": "What the text says about the customer's booking history/behaviour.",
        "values": ["unclear", "continued_multiple", "continued_once_more",
                   "single_booking_active", "lapsed"]},
    "continuation_risk": {
        "rq": "Q6",
        "desc": ("0 = clearly continuing/loyal, 1 = positive but not committed, "
                 "2 = leaning away or comparing alternatives, 3 = stopped/switched."),
        "values": [0, 1, 2, 3]},
    "journey_stage": {
        "rq": "Q6",
        "desc": "Which stage of the journey the text is mainly about.",
        "values": ["discovery", "first_booking", "service_delivery", "post_service",
                   "rebooking", "churned_or_stopping"]},
    "customer_tenure": {
        "rq": "Q6",
        "desc": "How experienced the customer is with the platform.",
        "values": ["unclear", "first_booking", "second_to_third", "long_term_repeat"]},
    "service_category": {
        "rq": "Q7",
        "desc": "The service the text is about.",
        "values": ["unclear", "ac_service_repair", "salon_beauty", "home_cleaning",
                   "pest_control", "plumbing_electrical_carpentry", "painting",
                   "appliance_repair", "water_purifier_native", "instahelp_daily_help",
                   "multiple"]},
    "city": {
        "rq": "Q7",
        "desc": "City, only if stated in the text or given in the subreddit context.",
        "values": ["unclear", "bengaluru", "delhi_ncr", "mumbai", "hyderabad",
                   "pune", "chennai", "kolkata", "other_india"]},
    "household_type": {
        "rq": "Q7",
        "desc": "Household type, only if stated.",
        "values": ["unclear", "family_with_kids", "family_other", "couple",
                   "single_or_bachelor", "elderly", "working_women_household"]},
    "discovery_channel": {
        "rq": "Q7",
        "desc": "How the customer first found Urban Company, only if stated.",
        "values": ["unclear", "social_or_ads", "friend_or_family", "google_search",
                   "app_store", "society_or_rwa", "offer_or_coupon", "already_known"]},
    "unmet_need": {
        "rq": "Q8",
        "desc": "The single most important UNMET need expressed (or none).",
        "values": ["none", "same_professional_continuity", "transparent_final_price",
                   "reliable_arrival_slot", "quality_guarantee_enforced",
                   "fast_dispute_resolution", "small_job_minimum_charge",
                   "trust_and_safety_assurance", "recurring_plan_or_subscription",
                   "aftercare_followup", "bundled_services_savings",
                   "urgent_same_day", "other"]},
}

FIELDS = list(CODEBOOK)
RISK_FIELD = "continuation_risk"
NON_INFORMATIVE = {"none", "none_stated", "unclear"}

# Starting guesses (0-1) for "how much can the company influence this need".
# This is MY judgement, editable in the app sidebar.
DEFAULT_CONTROLLABILITY = {
    "same_professional_continuity": 0.8, "transparent_final_price": 0.9,
    "reliable_arrival_slot": 0.7, "quality_guarantee_enforced": 0.8,
    "fast_dispute_resolution": 0.9, "small_job_minimum_charge": 0.6,
    "trust_and_safety_assurance": 0.7, "recurring_plan_or_subscription": 0.8,
    "aftercare_followup": 0.9, "bundled_services_savings": 0.8,
    "urgent_same_day": 0.5,
}
NEEDS = list(DEFAULT_CONTROLLABILITY)

# First-year weight: early-tenure customers matter most for repeat rate.
TENURE_WEIGHT = {"first_booking": 1.0, "second_to_third": 0.7,
                 "long_term_repeat": 0.3, "unclear": 0.6}


def value_ok(field: str, value) -> bool:
    if field not in CODEBOOK:
        return False
    allowed = CODEBOOK[field]["values"]
    if field == RISK_FIELD:
        return isinstance(value, int) and not isinstance(value, bool) and value in allowed
    return isinstance(value, str) and value in allowed


def prompt_block() -> str:
    lines = []
    for f, spec in CODEBOOK.items():
        vals = ", ".join(str(v) for v in spec["values"])
        lines.append(f'- {f} ({spec["rq"]}): {spec["desc"]}\n  allowed: [{vals}]')
    return "\n".join(lines)
