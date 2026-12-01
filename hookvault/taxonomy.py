"""
21-question multimodal direct-response ad taxonomy for TypeSafe Jev 1.14.

All 21 questions (14 choices, 5 calibrated yes/no `noul` checks, 2 rubric `score`
evaluations) execute in a single parallel System One API call per ad.
"""

SCHEMA_VERSION = 3

CHOICE_DIMENSIONS = [
    "target_gender",
    "business_model",
    "vertical",
    "sub_niche",
    "price_tier",
    "psych_angle",
    "script_archetype",
    "age_lifestage",
    "creative_format",
    "hook_type",
    "awareness_stage",
    "visual_style",
    "offer_type",
    "target_demographic",
]

TAXONOMY: dict = {
    "target_gender": {
        "type": "choice",
        "instructions": "Is this ad primarily targeted at men, women, or gender-agnostic/unisex buyers?",
        "criteria": {
            "women": "Clearly targeted at women (women's fashion/shapewear, makeup, female skincare, maternal/women's health)",
            "men": "Clearly targeted at men (menswear, men's grooming, male fitness/testosterone, men-targeted angle)",
            "unisex_agnostic": "Gender-agnostic / appeals broadly to both men and women (home goods, pets, food, tech, general wellness, travel)",
        },
    },
    "business_model": {
        "type": "choice",
        "instructions": "What type of product or business model is being advertised?",
        "criteria": {
            "physical_dtc_product": "Tangible physical consumer good shipped to the customer (apparel, supplements, gadgets, skincare, gear, food)",
            "service_or_local": "Done-for-you service, telehealth/clinic, agency, local business, or marketplace service",
            "course_or_coaching": "Online course, coaching program, masterclass, community, ebook, or info product",
            "saas_or_app": "Software, SaaS tool, AI product, or utility mobile app",
            "subscription_box": "Recurring subscription box, meal kit delivery, or ongoing membership club",
            "mobile_game": "Mobile game, video game, or gaming app",
        },
    },
    "vertical": {
        "type": "choice",
        "instructions": "Classify the primary industry vertical / niche of this ad (even if original metadata is Uncategorized).",
        "criteria": {
            "fashion_apparel": "Clothing, shoes, activewear, shapewear, jewelry, watches, bags, or eyewear",
            "beauty_skincare": "Skincare, cosmetics, haircare, fragrance, grooming, or personal care",
            "health_supplements": "Supplements, vitamins, wellness, sleep, pain relief, dental, or medical/telehealth",
            "fitness_sports": "Workouts, gym gear, athletic equipment, golf, running, or sports performance",
            "home_kitchen": "Home improvement, furniture, kitchenware, cleaning, bedding, decor, or garden",
            "food_beverage": "Snacks, drinks, coffee, nutrition bars, groceries, or meal delivery",
            "pets": "Dog, cat, or pet food, harnesses, toys, supplements, and pet care",
            "baby_kids": "Baby gear, kids toys, parenting, potty training, maternity, or kids clothing",
            "tech_gadgets": "Consumer electronics, accessories, phone gear, smart home, or SaaS/apps",
            "auto_mobility": "Cars, dash cams, e-bikes, scooters, motorcycle gear, or vehicle accessories",
            "travel_outdoor": "Luggage, flights, hotels, camping, hiking, or travel accessories",
            "education_info": "Courses, skills training, career/creator coaching, books, or learning platforms",
            "b2b_finance_services": "Finance, insurance, B2B software, marketing/agency services, or professional services",
            "gaming_entertainment": "Mobile/video games, streaming, media, or entertainment",
        },
    },
    "sub_niche": {
        "type": "choice",
        "instructions": "Classify the exact granular product sub-niche for this ad.",
        "criteria": {
            "skincare_antiaging": "Facial serums, moisturizers, cleansers, eye creams, acne, red light, anti-aging",
            "makeup_cosmetics": "Foundation, lip/eye makeup, brushes, beauty tools, lashes, nails",
            "haircare_grooming": "Shampoo, hair growth, styling tools, razors, beard/body grooming, fragrance",
            "vitamins_supplements": "Daily vitamins, greens, creatine, electrolytes, collagen, nootropics, gummies",
            "pain_posture_orthopedic": "Back/joint/foot/jaw pain relief, braces, insoles, posture, night guards, recovery",
            "sleep_stress_wellness": "Sleep aids, weighted blankets, pillows, mouth tape, stress relief, sauna/cold plunge",
            "gut_weight_telehealth": "Weight loss, GLP-1/telehealth, gut health, detox, hormone or medical clinics",
            "womens_fashion_shapewear": "Women's dresses, shapewear, bras, leggings, swimwear, loungewear",
            "mens_fashion_basics": "Men's tees, shirts, pants, underwear, suits, jackets, streetwear",
            "footwear_shoes": "Sneakers, barefoot shoes, hiking boots, sandals, comfort/orthopedic footwear",
            "jewelry_watches_eyewear": "Rings, necklaces, watches, sunglasses, prescription eyewear, bags/wallets",
            "fitness_equipment_gear": "Home gym gear, weights, bands, pull-up/core trainers, athletic accessories",
            "sports_golf_outdoor": "Golf training/gear, running, cycling, fishing, camping, hiking equipment",
            "coffee_functional_drinks": "Coffee, matcha, energy drinks, hydration powders, teas, mocktails/alcohol",
            "snacks_meal_delivery": "Protein snacks, healthy treats, jerky, pantry staples, prepared meal delivery",
            "dog_food_gear": "Dog harnesses, beds, toys, chews, dog food, dog supplements/training",
            "cat_pet_care": "Cat litter, cat toys/food, pet grooming, multi-pet cleaning/health",
            "baby_maternity_gear": "Strollers, carriers, nursing, diapers, potty training, baby monitors/essentials",
            "kids_toys_clothing": "Kids toys, educational kits, books, kids apparel/shoes, family games",
            "kitchen_cookware": "Pans, knives, blenders, espresso machines, food storage, kitchen gadgets",
            "cleaning_home_org": "Vacuums, cleaners, laundry, storage, closet/home organization tools",
            "bedding_furniture_decor": "Mattresses, sheets, rugs, lighting, chairs, wall art, indoor furniture",
            "garden_lawn_diy": "Lawn care, tools, patio/outdoor home, solar lights, pest control, DIY hardware",
            "consumer_tech_audio": "Projectors, headphones, speakers, cameras, smart home devices, wearables",
            "phone_desk_accessories": "Phone cases, chargers, mounts, desk setups, cables, laptop accessories",
            "auto_dashcam_care": "Dash cams, car detailing, seat covers, organizers, motorcycle/auto parts",
            "ebikes_scooters_mobility": "E-bikes, electric scooters, mobility aids, bikes, personal electric vehicles",
            "travel_luggage_flights": "Suitcases, backpacks, flight pillows, packing cubes, hotels, travel clubs",
            "creator_business_courses": "Marketing, ecommerce, trading, content creation, voice acting, business coaching",
            "skill_hobby_education": "Language apps, music/art lessons, golf/sport instruction, books, tutoring",
            "saas_productivity_ai": "AI tools, B2B SaaS, productivity apps, consumer utility apps, software",
            "finance_legal_b2b": "Banking, credit cards, insurance, tax/legal, agencies, B2B services",
            "mobile_video_games": "Mobile puzzle/strategy/RPG games, console/PC gaming, gaming accessories",
            "gifts_novelty_other": "Personalized gifts, novelty gadgets, art/crafts, seasonal or other niches",
        },
    },
    "price_tier": {
        "type": "choice",
        "instructions": "Estimate the likely consumer price tier of the advertised product or offer.",
        "criteria": {
            "free_or_freemium": "Free download, free app/game, free lead magnet, or $0 trial",
            "impulse_under_35": "Low-ticket impulse buy under ~$35 (accessories, snacks, basic consumables, small gadgets)",
            "mid_35_to_120": "Mid-ticket DTC purchase ~$35-$120 (apparel, supplements, skincare sets, shoes, pet gear)",
            "considered_120_to_400": "Considered purchase ~$120-$400 (premium cookware, tech, luggage, high-end wellness, starter courses)",
            "high_ticket_400_plus": "High-ticket ~$400+ (e-bikes, mattresses, furniture, coaching programs, clinics/services)",
        },
    },
    "psych_angle": {
        "type": "choice",
        "instructions": "What core psychological buying motivation drives this ad?",
        "criteria": {
            "pain_relief_fix": "Escaping physical pain, discomfort, embarrassment, or an annoying daily problem",
            "attractiveness_confidence": "Looking better, feeling confident, anti-aging, flattering fit, beauty/status",
            "convenience_time_saving": "Faster, easier, less mess, effortless shortcut or hack",
            "deal_value_smart_buy": "Huge discount, better value than expensive alternatives, saving money",
            "health_longevity_energy": "Better sleep, energy, strength, gut health, clean ingredients, longevity",
            "protection_care_loved_ones": "Keeping kids, pets, family, or property safe, happy, and cared for",
            "mastery_income_growth": "Learning a skill, making money, career freedom, self-improvement",
            "fun_novelty_identity": "Entertainment, cool gadget factor, giftability, or tribal identity/lifestyle",
        },
    },
    "script_archetype": {
        "type": "choice",
        "instructions": "Classify the overarching creative / persuasion playbook archetype used.",
        "criteria": {
            "problem_agitate_solve": "Classic PAS: call out pain, twist the knife, reveal product as the solution",
            "us_vs_them_comparison": "Directly contrasts old way / overpriced competitor vs this smarter product",
            "ugly_native_organic": "Lo-fi, unpolished, native social post, green screen, or Notes/meme style",
            "authority_science_proof": "Doctor/expert/founder test, lab data, mechanism breakdown, or myth-busting",
            "social_proof_bandwagon": "Reviews, viral sellout, customer reaction mashup, 'everyone is switching'",
            "founder_mission_story": "Personal origin story, craftsmanship, small-business vulnerability or mission",
            "offer_stack_direct_promo": "Front-loaded discount, bundle value stack, Black Friday/seasonal urgency",
            "visual_demo_satisfy": "Show-don't-tell sensory demo, unboxing, transformation, or ASMR visual proof",
            "storytime_skit_hook": "Narrative anecdote, mini-drama, humor, or POV skit that pivots into the product",
        },
    },
    "age_lifestage": {
        "type": "choice",
        "instructions": "Identify the primary age group or life stage targeted by this ad.",
        "criteria": {
            "young_adult_18_30": "Gen Z / young adults (18-30), students, trend-led or entry-level lifestyle",
            "adult_25_45": "Working-age adults (25-45), professionals, lifestyle upgraders",
            "mature_45_plus": "Mature adults / seniors (45-65+), longevity, joint/foot pain, aging skincare",
            "parents_families": "Expecting parents, moms, dads, or families buying for babies/kids/household",
            "all_ages": "Broad all-ages consumer appeal without a specific age or life-stage angle",
        },
    },
    "creative_format": {
        "type": "choice",
        "instructions": "Classify the primary creative format of this ad.",
        "criteria": {
            "ugc_talking_head": "Creator speaking directly to camera, review, or phone-shot UGC",
            "product_demo": "Product demonstration, how-to tutorial, or feature walkthrough",
            "before_after": "Before-and-after transformation or visual proof reveal",
            "founder_story": "Brand founder, maker, or behind-the-scenes story",
            "skit_pov": "Comedy skit, roleplay, POV scenario, or entertainment-led video",
            "testimonial_social_proof": "Customer testimonial, reaction mashup, or press/review compilation",
            "comparison_us_vs_them": "Side-by-side comparison vs competitors or old way vs new way",
            "studio_lifestyle": "Polished studio commercial, aesthetic lifestyle b-roll, or clean product hero",
            "static_offer_banner": "Graphic design / typography-heavy promo, sale banner, or feature callout card",
            "listicle_educational": "Numbered reasons why, myth-busting, or educational explainer",
        },
    },
    "hook_type": {
        "type": "choice",
        "instructions": "Classify the primary opening hook strategy used to stop the scroll.",
        "criteria": {
            "pain_callout": "Calls out a specific frustration, symptom, or relatable problem",
            "curiosity_secret": "Teases a hidden hack, secret, surprising fact, or 'didn't know' angle",
            "contrarian_pattern_interrupt": "Challenges conventional wisdom ('Stop doing X', bold/shocking claim)",
            "social_proof_viral": "Leads with viral demand, reviews, sell-out proof, or authority endorsement",
            "offer_discount": "Leads immediately with a discount, price anchor, bundle, or free gift",
            "visual_transformation": "Leads with a striking visual result, unboxing, or satisfying demo",
            "question_hook": "Opens with a direct qualifying or intriguing question to the viewer",
            "direct_product_benefit": "States the core product benefit or unique mechanism upfront",
            "storytime_relatable": "Opens with a personal anecdote, confession, or relatable life moment",
        },
    },
    "awareness_stage": {
        "type": "choice",
        "instructions": "Identify the primary Eugene Schwartz customer awareness stage this ad targets.",
        "criteria": {
            "unaware": "Story, entertainment, or curiosity hook for viewers not yet thinking about the problem",
            "problem_aware": "Agitates a clear pain point or desire before introducing the product category",
            "solution_aware": "Compares approaches/mechanisms and positions this product as the better solution",
            "product_aware": "Assumes familiarity with the brand/product and overcomes objections with proof or features",
            "most_aware": "Direct conversion push built around a discount, bundle, urgency, or restock offer",
        },
    },
    "visual_style": {
        "type": "choice",
        "instructions": "Classify the dominant visual production style of the creative.",
        "criteria": {
            "raw_ugc_phone": "Native phone-shot, casual lighting, TikTok/Reels organic aesthetic",
            "polished_studio": "High-production studio lighting, crisp product photography or commercial video",
            "graphic_typography": "Heavy graphic layout, bold text banners, badges, callout arrows, or charts",
            "before_after_split": "Split-screen, side-by-side comparison, or explicit before/after visual",
            "editorial_lifestyle": "Aspirational real-world lifestyle photography or cinematic b-roll",
            "meme_native": "Meme format, Notes-app/iMessage/Reddit screenshot, or lo-fi native social graphic",
        },
    },
    "offer_type": {
        "type": "choice",
        "instructions": "Classify the primary commercial offer or conversion incentive present in the ad.",
        "criteria": {
            "none_brand_value": "No explicit promo/discount; sells purely on product value or brand appeal",
            "percent_or_dollar_off": "Explicit percentage off, dollar discount, or sale price",
            "bundle_bogo": "Multi-pack bundle, BOGO, or tiered savings offer",
            "free_gift_or_shipping": "Free gift with purchase or free shipping highlight",
            "risk_free_guarantee": "Money-back guarantee, free trial, or risk-reversal promise",
            "subscription_trial": "Starter kit, subscription discount, or introductory trial",
            "scarcity_limited": "Limited-time drop, seasonal sale, or selling-out/restock urgency",
        },
    },
    "target_demographic": {
        "type": "choice",
        "instructions": "Identify the primary target buyer demographic of this ad.",
        "criteria": {
            "women": "Primarily targeted at women (skincare, women's apparel, beauty, feminine wellness)",
            "men": "Primarily targeted at men (menswear, grooming, male fitness/supplements, gear)",
            "parents_families": "Parents, moms, dads, babies, kids, or household family buyers",
            "seniors_50plus": "Older adults / 50+ audience (joint relief, mature skin, longevity, comfort)",
            "pet_owners": "Dog, cat, or pet owners",
            "fitness_athletes": "Gym-goers, runners, outdoor/sports enthusiasts",
            "broad_unisex": "General broad consumer audience not specific to gender or age",
        },
    },
    "has_strong_hook": {
        "type": "noul",
        "instructions": "Does this ad open with a clear, specific, scroll-stopping hook in the first 5 seconds or headline?",
    },
    "has_social_proof": {
        "type": "noul",
        "instructions": "Does the ad include social proof (reviews, star ratings, customer count, press, UGC endorsement, or authority)?",
    },
    "has_urgency_or_scarcity": {
        "type": "noul",
        "instructions": "Does the ad use urgency, time-limited promos, or scarcity cues?",
    },
    "has_text_overlay": {
        "type": "noul",
        "instructions": "Does the creative feature visible text overlays, captions, or graphic callouts?",
    },
    "is_direct_response": {
        "type": "noul",
        "instructions": "Is this a direct-response performance ad engineered for immediate clicks/conversions rather than pure brand awareness?",
    },
    "hook_strength": {
        "type": "score",
        "instructions": "Rate the scroll-stopping power and clarity of the opening hook.",
        "criteria": ["weak", "average", "strong", "scroll_stopping"],
    },
    "overall_creative_quality": {
        "type": "score",
        "instructions": "Rate the overall direct-response creative effectiveness (hook, clarity, proof, offer, visual execution).",
        "criteria": ["poor", "average", "strong", "winning_tier"],
    },
}


def summarize_answers(answers: dict) -> dict:
    """Flatten Jev's rich answer dict into easy-to-query top-level labels and confidence values."""
    flat = {}
    for qname, ans in answers.items():
        qtype = ans.get("type")
        if qtype == "choice":
            flat[qname] = ans.get("choice")
            flat[f"{qname}_conf"] = ans.get("confidence")
        elif qtype == "noul":
            flat[qname] = ans.get("noul")
        elif qtype == "score":
            flat[qname] = ans.get("score")
            flat[f"{qname}_conf"] = ans.get("confidence")
    return flat
