import os
import json
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# ── State that updates after each line ──────────────────────
previous_risk     = "LOW"
previous_distress = "LOW"
known_facts       = "None so far"

# ── Incoming transcript line ─────────────────────────────────
new_line = "There is smoke coming from the kitchen and it is spreading fast"

# ── Build the prompt ─────────────────────────────────────────
prompt = f"""You are a real-time emergency call monitoring agent.
The call transcript is arriving line by line.

You are given:
1) Previous incident_risk_level
2) Previous distress_level
3) Known structured facts about the call so far
4) The NEW incoming transcript line

Your task is to:
1) Update incident_risk_level ONLY if the new line increases severity.
2) Update distress_level ONLY if communication instability increases.
3) Extract any key entities from the new line (location, time, people, hazards, etc.)
4) Identify any newly missing critical safety information.
5) Recommend escalation level.

IMPORTANT RULES:
- Do NOT downgrade risk or distress unless the new line clearly indicates resolution.
- Focus primarily on the NEW incoming line.
- Use the structured facts as context only.
- Do NOT re-analyze past lines.
- Do NOT calculate numeric scores.
- Return JSON ONLY. No explanation. No markdown. No extra text outside the JSON.

--------------------------------
INCIDENT RISK LEVEL OPTIONS:
LOW | MODERATE | HIGH | CRITICAL

DISTRESS LEVEL OPTIONS:
LOW | ELEVATED | HIGH | EXTREME

ESCALATION OPTIONS:
NO_ESCALATION | MONITOR_AND_CLARIFY | ESCALATE_TO_HIGH_PRIORITY | IMMEDIATE_CRITICAL_ESCALATION

Rules:
- CRITICAL risk → IMMEDIATE_CRITICAL_ESCALATION
- HIGH + ongoing threat → ESCALATE_TO_HIGH_PRIORITY
- Key info missing → MONITOR_AND_CLARIFY
- LOW/MODERATE, no active threat → NO_ESCALATION

--------------------------------
EXTRACTED ENTITY TYPES:
- location: street address, building, floor, room, landmark
- people: number of people, ages, trapped/injured status
- hazard: fire, smoke, gas, weapon, medical condition
- time: when it started, how long ago, urgency window
- contact: caller phone number, name, relationship to victim
- vehicle: description, plate, direction of travel
- other: any other operationally useful named entity

--------------------------------
OUTPUT FORMAT (JSON ONLY):
{{
  "incident_risk_level": "...",
  "distress_level": "...",
  "extracted_entities": {{
    "location": null,
    "people": null,
    "hazard": null,
    "time": null,
    "contact": null,
    "vehicle": null,
    "other": null
  }},
  "updated_known_facts": ["concise structured bullet points"],
  "new_missing_information": [],
  "suggested_questions": [],
  "escalation_recommendation": "..."
}}

Only populate extracted_entities fields where info is present. Leave as null if not mentioned.

--------------------------------
INPUT:
Previous incident_risk_level: {previous_risk}
Previous distress_level: {previous_distress}

Known facts so far:
{known_facts}

New incoming line:
"{new_line}"
"""

# ── Call the API ─────────────────────────────────────────────
response = client.responses.create(
    model="gpt-4.1-mini",
    input=[
        {
            "role": "system",
            "content": """You are a real-time emergency call monitoring agent.
You ONLY return valid JSON. Never explain. Never ask questions.
Never add any text outside the JSON."""
        },
        {
            "role": "user",
            "content": prompt
        }
    ]
)

# ── Extract and parse ────────────────────────────────────────
raw = response.output[0].content[0].text
raw = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
parsed = json.loads(raw)

# ── Pretty print ─────────────────────────────────────────────
print("\n" + "="*50)
print("  🚨 EMERGENCY CALL ANALYSIS")
print("="*50)
print(f"  Risk Level:  {parsed['incident_risk_level']}")
print(f"  Distress:    {parsed['distress_level']}")
print(f"  Escalation:  {parsed['escalation_recommendation']}")

print("\n📍 Extracted Entities:")
for key, val in parsed["extracted_entities"].items():
    if val:
        print(f"  {key.capitalize():<12} {val}")

print("\n📋 Known Facts:")
for fact in parsed["updated_known_facts"]:
    print(f"  • {fact}")

print("\n❓ Missing Information:")
for item in parsed["new_missing_information"]:
    print(f"  • {item}")

print("\n💬 Suggested Questions:")
for q in parsed["suggested_questions"]:
    print(f"  → {q}")

print("="*50 + "\n")

# ── Update state for next line ───────────────────────────────
previous_risk     = parsed["incident_risk_level"]
previous_distress = parsed["distress_level"]
known_facts       = "\n".join(f"- {f}" for f in parsed["updated_known_facts"])
