import json
import os
import tempfile
from datetime import datetime
import gradio as gr
from dotenv import load_dotenv
from fpdf import FPDF
from groq import Groq

load_dotenv()
client = Groq()

STATE_FILE = "running_plan.json"
COLUMNS = ["Time", "Task", "Priority", "Location", "Notes"]

def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data.get("schedule"), list):
                # Ensure older 4-column rows safely expand to 5 columns
                normalized = [(list(r) + ["", "", "", "", ""])[:5] for r in data["schedule"]]
                return {"notes": data.get("notes", []), "schedule": normalized}
    return {"notes": [], "schedule": []}

def save_state(notes, schedule_rows):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump({"notes": notes, "schedule": schedule_rows}, f, indent=2)

def clean_pdf_text(text):
    return str(text).encode("latin-1", "replace").decode("latin-1")

def save_pdf_file(rows):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)

    # Title Banner
    pdf.set_fill_color(79, 70, 229)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 18)
    pdf.cell(0, 14, "  AI Planner - Daily Schedule", ln=True, fill=True)

    # Date Subtitle
    pdf.set_text_color(100, 116, 139)
    pdf.set_font("Helvetica", "I", 10)
    generated_on = datetime.now().strftime("%B %d, %Y at %I:%M %p")
    pdf.cell(0, 8, f"Generated on {generated_on}", ln=True)
    pdf.ln(4)

    if not rows:
        pdf.set_text_color(30, 41, 59)
        pdf.set_font("Helvetica", "", 12)
        pdf.cell(0, 10, "No tasks scheduled yet.", ln=True)
    else:
        # 5 Columns totaling 190mm width
        col_widths = [28, 52, 24, 38, 48]
        max_chars = [14, 26, 11, 19, 24]

        pdf.set_fill_color(224, 231, 255)
        pdf.set_text_color(30, 27, 75)
        pdf.set_font("Helvetica", "B", 10)
        for i, col_name in enumerate(COLUMNS):
            pdf.cell(col_widths[i], 10, f" {col_name}", border=1, fill=True)
        pdf.ln()

        pdf.set_font("Helvetica", "", 9)
        for row_idx, row in enumerate(rows):
            padded = (list(row) + ["", "", "", "", ""])[:5]
            fill = row_idx % 2 == 1
            pdf.set_fill_color(248, 250, 252)

            for i, cell in enumerate(padded):
                text = clean_pdf_text(cell).strip()
                if i == 2 and text.lower() == "high":
                    pdf.set_text_color(220, 38, 38)
                    pdf.set_font("Helvetica", "B", 9)
                elif i == 2 and text.lower() == "medium":
                    pdf.set_text_color(217, 119, 6)
                    pdf.set_font("Helvetica", "B", 9)
                else:
                    pdf.set_text_color(30, 41, 59)
                    pdf.set_font("Helvetica", "", 9)

                limit = max_chars[i]
                display_text = (text[:limit - 3] + "...") if len(text) > limit else text
                pdf.cell(col_widths[i], 9, f" {display_text}", border=1, fill=fill)
            pdf.ln()

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf", prefix="ai_planner_")
    tmp.close()
    pdf.output(tmp.name)
    return tmp.name

def transcribe_audio(audio_path):
    with open(audio_path, "rb") as audio_file:
        return client.audio.transcriptions.create(
            file=(audio_path, audio_file.read()),
            model="whisper-large-v3-turbo",
            response_format="text"
        ).strip()

def add_entry(audio_path, text_note, priority_choice, current_table):
    state = load_state()

    existing_rows = current_table.values.tolist() if hasattr(current_table, "values") else (current_table or [])
    existing_rows = [r for r in existing_rows if any(str(c).strip() for c in r)]

    parts = []
    if audio_path:
        spoken = transcribe_audio(audio_path)
        if spoken:
            parts.append(spoken)
    if text_note and text_note.strip():
        parts.append(text_note.strip())

    if not parts:
        history_text = "\n".join(f"• {n}" for n in state["notes"])
        return history_text, existing_rows, save_pdf_file(existing_rows), None, ""

    combined_note = " | ".join(parts)
    if priority_choice != "Auto (AI Decides)":
        log_entry = f"[{priority_choice}] {combined_note}"
    else:
        log_entry = combined_note

    state["notes"].append(log_entry)

    priority_rule = (
        "Assign an appropriate Priority ('High', 'Medium', or 'Low') based on urgency/importance."
        if priority_choice == "Auto (AI Decides)"
        else f"Set the Priority for the newly added/updated task strictly to '{priority_choice}'."
    )

    response = client.chat.completions.create(
        model="openai/gpt-oss-120b",
        response_format={"type": "json_object"},
        messages=[
            {
                "role": "system",
                "content": (
                    "You are an intelligent daily planner engine. You maintain a structured schedule as JSON.\n"
                    "Given the CURRENT SCHEDULE rows and a NEW USER INPUT, update the schedule.\n"
                    "Rules:\n"
                    "1. KEEP all existing tasks unless the new input modifies, reschedules, or cancels them.\n"
                    "2. Each task must have 5 fields: 'Time', 'Task', 'Priority', 'Location', and 'Notes'.\n"
                    f"3. {priority_rule}\n"
                    "4. For 'Location': fill it in ONLY if the user mentioned a place/location. Otherwise leave it as \"\". "
                    "If the user later provides a location for an existing task, update that task's 'Location' field.\n"
                    "5. For 'Notes': capture any extra context, reminders, or details mentioned (e.g., 'Bring reports', 'Prep slides'). "
                    "Leave as \"\" if none were mentioned, and update it if the user adds details later.\n"
                    "6. Sort tasks chronologically by 'Time'.\n"
                    "7. Return ONLY valid JSON in this exact format:\n"
                    "{\"schedule\": [{\"Time\": \"09:00 AM\", \"Task\": \"Doctor Appointment\", \"Priority\": \"High\", \"Location\": \"City Clinic\", \"Notes\": \"Bring lab reports\"}]}"
                )
            },
            {
                "role": "user",
                "content": (
                    f"CURRENT SCHEDULE:\n{json.dumps(existing_rows)}\n\n"
                    f"NEW USER INPUT:\n{combined_note}"
                )
            }
        ]
    )

    parsed = json.loads(response.choices[0].message.content)
    updated_rows = [
        [
            item.get("Time", ""),
            item.get("Task", ""),
            item.get("Priority", "Medium"),
            item.get("Location", ""),
            item.get("Notes", "")
        ]
        for item in parsed.get("schedule", [])
    ]

    save_state(state["notes"], updated_rows)
    history_text = "\n".join(f"• {n}" for n in state["notes"])

    return history_text, updated_rows, save_pdf_file(updated_rows), None, ""

def on_table_edit(edited_table):
    state = load_state()
    rows = edited_table.values.tolist() if hasattr(edited_table, "values") else (edited_table or [])
    rows = [r for r in rows if any(str(c).strip() for c in r)]
    save_state(state["notes"], rows)
    return save_pdf_file(rows)

def clear_planner():
    save_state([], [])
    return "", [], save_pdf_file([]), None, ""

custom_css = """
.header-banner {
    background: linear-gradient(135deg, #4f46e5 0%, #7c3aed 100%);
    padding: 20px 24px;
    border-radius: 12px;
    color: white;
    margin-bottom: 12px;
}
.header-banner h1 {
    color: white !important;
    margin: 0 !important;
    font-size: 1.8rem !important;
}
.header-banner p {
    color: #e0e7ff !important;
    margin: 4px 0 0 0 !important;
}
#download-btn {
    background: linear-gradient(135deg, #059669 0%, #10b981 100%) !important;
    color: white !important;
    border: none !important;
    font-weight: 600 !important;
    font-size: 1rem !important;
    padding: 12px !important;
    border-radius: 8px !important;
}
#download-btn:hover {
    opacity: 0.92 !important;
}
footer {
    display: none !important;
}
"""

initial_state = load_state()
initial_history = "\n".join(f"• {n}" for n in initial_state["notes"])
initial_rows = initial_state["schedule"]

theme = gr.themes.Soft(
    primary_hue="indigo",
    secondary_hue="violet",
    neutral_hue="slate"
)

with gr.Blocks(title="AI Planner", theme=theme, css=custom_css) as demo:
    gr.HTML(
        """
        <div class="header-banner">
            <h1>✨ AI Planner</h1>
            <p>Speak or type your plans anytime — AI organizes, prioritizes, and updates your schedule live.</p>
        </div>
        """
    )

    with gr.Row(equal_height=False):
        with gr.Column(scale=1):
            gr.Markdown("### Add a Task (Voice or Text)")
            audio_input = gr.Audio(
                sources=["microphone", "upload"],
                type="filepath",
                label="🎙️ Speak Your Task"
            )
            text_input = gr.Textbox(
                placeholder="Or type quietly here (e.g., 'Team sync at 3 PM in Room 4B, bring project notes')...",
                label="⌨️ Type Your Task",
                lines=2
            )
            priority_input = gr.Radio(
                choices=["Auto (AI Decides)", "High", "Medium", "Low"],
                value="Auto (AI Decides)",
                label="⚡ Task Priority"
            )
            with gr.Row():
                add_btn = gr.Button("➕ Add to Schedule", variant="primary", scale=2)
                clear_btn = gr.Button("🗑️ Clear Day", variant="stop", scale=1)

            gr.Markdown("### 📝 Inputs Captured So Far")
            notes_log = gr.Textbox(
                value=initial_history,
                lines=7,
                interactive=False,
                show_label=False,
                placeholder="Your voice and typed notes will appear here..."
            )

        with gr.Column(scale=1):
            gr.Markdown("### Your Live Schedule *(Click any cell to edit directly)*")
            schedule_table = gr.Dataframe(
                headers=COLUMNS,
                datatype=["str", "str", "str", "str", "str"],
                value=initial_rows,
                interactive=True,
                row_count=(1, "dynamic"),
                col_count=(5, "fixed"),
                wrap=True
            )
            download_btn = gr.DownloadButton(
                "⬇️ Download Schedule (PDF)",
                value=save_pdf_file(initial_rows),
                elem_id="download-btn"
            )

    add_btn.click(
        fn=add_entry,
        inputs=[audio_input, text_input, priority_input, schedule_table],
        outputs=[notes_log, schedule_table, download_btn, audio_input, text_input]
    )

    schedule_table.change(
        fn=on_table_edit,
        inputs=[schedule_table],
        outputs=[download_btn]
    )

    clear_btn.click(
        fn=clear_planner,
        inputs=[],
        outputs=[notes_log, schedule_table, download_btn, audio_input, text_input]
    )

demo.launch(
    server_name="0.0.0.0",
    server_port=int(os.environ.get("PORT", 7860))
)