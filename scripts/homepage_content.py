"""Starting content for the homepage, as the website has it built in (`src/data/homepage.ts`)."""

from typing import Any

from scripts.importing import Picture


HOMEPAGE: dict[str, dict[str, Any]] = {
    "hero": {
        "heading": "70+ *Years*\nYoung, Still\nAhead of\nthe Ad Game.",
        "description": "Explore everything from Madras roots to modern advertising, disrupt with distinction.",
        "collage": Picture(
            "hero-collage.webp",
            "Homepage hero collage",
            "Collage of the Ripon Building in Chennai with palm trees, the Ad Club eye mark, a film clapperboard and vintage print fragments",
        ),
    },
    "heartbeat": {
        "heading": "The *Heartbeat*\nof Creativity\nsince 1956.",
        "description": "AdClub Madras has been at the heart of Chennai’s advertising industry since 1956, bringing together creative minds, advertising professionals, media leaders, marketers, and students.",
        "editorial_text": "A command center for innovation that invites you to take center stage. Rooted in rich advertising heritage, we’re future-ready and unrivaled. We serve as a catalyst to propel your bold ideas, a space where visionary leaders can converge, and careers accelerate.",
        "button_label": "Explore Our Journey",
        "button_link": "/about",
        "cards": [
            {
                "title": "Bold Ideas",
                "subtitle": "Creative Innovation",
                "icon": Picture("heartbeat/icon-bold-ideas.webp", "Bold Ideas icon"),
            },
            {
                "title": "Visionary Minds",
                "subtitle": "Industry Connections",
                "icon": Picture("heartbeat/icon-visionary-minds.webp", "Visionary Minds icon"),
            },
            {
                "title": "Career Growth",
                "subtitle": "Future Opportunities",
                "icon": Picture("heartbeat/icon-career-growth.webp", "Career Growth icon"),
            },
        ],
        "outline_text": "SINCE 1956.",
    },
    "advertising-dna": {
        "heading": "Advertising *DNA.*",
        "text": (
            "For over four decades, we’ve honored excellence through MADDYs Advertising Awards, spotlighting the best in the business and inspiring the next generation of talent."
            "\n\n"
            "In 2024, the MADDYs Awards broke records with unprecedented entries and introduced India’s first Musical Logo (MOGO) — proving our commitment to innovation, relevance, and active creative community participation."
        ),
        "photo": Picture(
            "dna/photo-main.webp",
            "MADDYs awards night",
            "Guests mingling in a packed ballroom at the MADDYs awards night, trophies displayed in front of the stage",
        ),
        "caption": "Our advertising and creative community in Chennai powers through a year-round calendar of marketing and advertising events in the city, setting the standard for what’s next globally.",
    },
    "maddys": {
        "heading": "Where *Creativity*\nEarns\nRecognition.",
        "text": (
            "For over four decades, MADDYs has celebrated excellence in advertising, recognising outstanding creative ideas and the talent behind them."
            "\n\n"
            "The awards continue to bring together advertising professionals and creative agencies, encouraging innovation and recognising exceptional work."
        ),
        "button_label": "Explore MADDYS",
        "button_link": "/events",
        "pencil": Picture(
            "maddys/pencil.webp",
            "MADDYS golden pencil",
            "Golden pencil engraved “MADDYS 2026, 44th Madras Advertising Club Awards”",
        ),
    },
    "education": {
        "heading": "Advertising *Education*\nfor Tomorrow’s\nTrailblazers.",
        "statement": "We don’t just host events, we build futures.",
        "text": "Through our flagship Post Graduate Diploma in\nAdvertising & Marketing (PGDAM), professionals can\nupskill, sharpen expertise, and stay ahead of industry\ntrends. Deputed colleagues and students gain exclusive member discounts, making\nadvertising future-focussed education in Chennai more accessible, and impactful.",
        "photo": Picture(
            "education/programme-photo.webp",
            "PGDAM class",
            "Sepia photograph of a PGDAM class: students with laptops around a conference table listening to a faculty member",
        ),
        "button_label": "Learn More",
        "button_link": "/pgda/2026-2027",
    },
    "industry-growth": {
        "heading": "Grow with\nthe *Advertising*\nIndustry.",
        "text": "Be part of a community that defines advertising in India, right here in Chennai, where creativity thrives, careers accelerate, and bold ideas find their stage. For decades, Ad Club Madras has been the place where the industry’s brightest minds come together to inspire, educate, and engage. This is more than a calendar of events; it’s a movement that keeps the pulse of advertising alive and future-ready.",
        "button_label": "Learn More",
        "button_link": "/membership",
        "caption": "Bold ideas find their stage.",
        "programmes": [
            {
                "title": "PGDAM",
                "photo": Picture(
                    "industry/inspire.png", "Club room, PGDAM", "Sepia photograph of the Advertising Club Madras club room, PGDAM"
                ),
                "link": "",
            },
            {
                "title": "Elevate",
                "photo": Picture(
                    "industry/educate.png", "Club room, Elevate", "Sepia photograph of the Advertising Club Madras club room, Elevate"
                ),
                "link": "",
            },
            {
                "title": "Admates",
                "photo": Picture(
                    "industry/engage.png", "Club room, Admates", "Sepia photograph of the Advertising Club Madras club room, Admates"
                ),
                "link": "",
            },
        ],
    },
    "membership": {
        "heading": "Don’t Just *Disrupt,*\nDo It With\nDistinction.",
        "text": "Because this is where Chennai’s advertising story is written every day. At Ad Club Madras, you don’t just watch the industry evolve, you’re part of the movement that drives it. From the iconic MADDYs that celebrates creativity, to PGDAM that shapes tomorrow’s leaders, we’ve set the stage, and the spotlight is on you.",
        "motto": "INSPIRE. EDUCATE. ENGAGE.",
        "statement": "Join us to Inspire. Educate. Engage. And be the heartbeat of India’s advertising community.",
        "photo": Picture(
            "membership/event-crowd.webp",
            "Awards evening guests",
            "Guests mingling in a ballroom at an awards evening, trophies displayed beside the stage",
        ),
        "button_label": "Explore Membership",
        "button_link": "/membership",
        "second_button_label": "Join Ad Club Madras",
        "second_button_link": "/membership",
    },
    "upcoming-events": {
        "heading": "Upcoming *Events.*",
        "description": "Discover upcoming talks, creative sessions, and industry conversations that inspire, connect, and engage.",
        "button_label": "View All Events",
        "button_link": "/events",
        "empty_message": "New talks and sessions are being scheduled. See the full calendar for what’s coming up.",
    },
    "gallery": {
        "heading": "Discover Our *Gallery*\nMoments.",
        "description": "Explore photographs and memorable moments from AdClub Madras events, industry gatherings, workshops, and advertising award celebrations.",
        "button_label": "View All",
        "button_link": "/gallery",
    },
    "seo": {
        "title": "Advertising Club Madras",
        "description": "The advertising & marketing community of Chennai since 1956. MADDYs, PGDAM, #AdTalks, events and membership.",
        "share_image": None,
        "hide_from_search": False,
    },
}
