from django.db import migrations


STARTUPS = [
    {
        "public_id": "st-1",
        "name": "KinetixBotics",
        "tagline": "Autonomous warehouse picking robots powered by edge vision-language models.",
        "category": "AI & Robotics",
        "founded": "March 2024",
        "founders": "Vikram Rao & Ananya Iyer",
        "market_value": 45000000,
        "website": "https://www.bostondynamics.com",
        "video_url": "https://www.youtube.com/watch?v=fn3KWM1kuAw",
        "story": "Started in a 400 sq.ft hardware garage in Bengaluru, KinetixBotics began by retrofitting low-cost depth cameras onto 6-axis robotic arms. Over 14 months, the team trained a proprietary tactile grasping model across 120,000 SKUs, reducing warehouse fulfillment errors by 94% and signing 3 Tier-1 logistics pilots.",
        "milestones": [
            "TRL-7 Hardware Prototype",
            "3 Paid Enterprise Pilots",
            "2 Patents Filed",
            "₹18L Monthly ARR",
        ],
        "accent": "from-emerald-500 to-teal-600",
    },
    {
        "public_id": "st-2",
        "name": "HelioGrid Solar",
        "tagline": "AI-orchestrated peer-to-peer microgrid trading for commercial rooftops.",
        "category": "CleanTech",
        "founded": "August 2023",
        "founders": "Rohan Deshmukh & Meera Krishnan",
        "market_value": 32000000,
        "website": "https://www.tesla.com/energy",
        "video_url": "",
        "story": "Built after witnessing 28% daytime solar curtailment across industrial zones in Pune. Our team engineered an IoT smart-inverter bridge paired with a real-time bidding engine so factories can sell surplus kilowatt-hours directly to neighboring EV charging hubs within milliseconds.",
        "milestones": [
            "4.2 MW Connected Capacity",
            "MNRE Sandbox Approved",
            "18 Industrial Clients",
        ],
        "accent": "from-amber-500 to-orange-600",
    },
    {
        "public_id": "st-3",
        "name": "PayPulse Ledger",
        "tagline": "Instant cross-border B2B treasury & automated GST/FX reconciliation.",
        "category": "FinTech",
        "founded": "January 2024",
        "founders": "Siddharth Malhotra & Tanya Kapoor",
        "market_value": 58000000,
        "website": "https://stripe.com",
        "video_url": "",
        "story": "Born out of frustration with 5-day SWIFT settlement delays for Indian SaaS exporters. We integrated virtual multi-currency accounts with automated e-FIRC generation, cutting FX spread fees by 65% and processing ₹14 Cr in annualized B2B volume within 8 months of launch.",
        "milestones": [
            "SOC2 Type II Certified",
            "₹14 Cr Processed Volume",
            "420+ Export SMEs",
        ],
        "accent": "from-indigo-500 to-blue-600",
    },
    {
        "public_id": "st-4",
        "name": "BioScan Diagnostics",
        "tagline": "Smartphone-based retinal & anemia screening for rural primary clinics.",
        "category": "HealthTech",
        "founded": "November 2023",
        "founders": "Dr. Arjun Nair & Sneha Kulkarni",
        "market_value": 25000000,
        "website": "https://www.who.int",
        "video_url": "",
        "story": "Developed alongside ophthalmologists in Chennai, BioScan pairs a ₹1,200 clip-on optical lens with an offline-first neural network that detects diabetic retinopathy and hemoglobin levels in 12 seconds without lab blood draws.",
        "milestones": [
            "CDSCO Class B Cleared",
            "28,000+ Patient Screenings",
            "96.4% Clinical Sensitivity",
        ],
        "accent": "from-rose-500 to-pink-600",
    },
    {
        "public_id": "st-5",
        "name": "SynthForge AI",
        "tagline": "Zero-hallucination synthetic data pipelines for regulated banking models.",
        "category": "AI & Robotics",
        "founded": "June 2024",
        "founders": "Karthik Subramanian & Neha Verma",
        "market_value": 24000000,
        "website": "https://huggingface.co",
        "video_url": "",
        "story": "Created by two former quantitative risk engineers. SynthForge uses differential privacy guarantees to generate statistically identical twin datasets of sensitive banking ledgers, letting AI teams train fraud models 6x faster without exposing PII.",
        "milestones": [
            "Differential Privacy Audited",
            "2 Private Banks in POC",
            "Sub-50ms Inference API",
        ],
        "accent": "from-purple-500 to-indigo-600",
    },
]


def seed_startups(apps, schema_editor):
    Startup = apps.get_model("enquiries", "Startup")
    database = schema_editor.connection.alias
    for data in STARTUPS:
        Startup.objects.using(database).get_or_create(
            public_id=data["public_id"],
            defaults={**data, "is_approved": True},
        )


def unseed_startups(apps, schema_editor):
    Startup = apps.get_model("enquiries", "Startup")
    database = schema_editor.connection.alias
    Startup.objects.using(database).filter(
        public_id__in=[data["public_id"] for data in STARTUPS]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("enquiries", "0002_startup_mentoroffer_investoroffer"),
    ]

    operations = [
        migrations.RunPython(seed_startups, unseed_startups),
    ]
