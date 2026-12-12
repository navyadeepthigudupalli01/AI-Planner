# AI Planner

An incremental, voice-and-text daily planner built with Python, Groq, and Gradio. Speak or type scattered tasks throughout the day, and the AI automatically merges, prioritizes, and structures them into an editable live schedule with one-click PDF export.

## Features
- Voice & Text Input: Record tasks via microphone (`whisper-large-v3-turbo`) or type them quietly.
- Incremental Schedule Merging: Remembers existing tasks and updates specific details (like adding a location or notes later) without wiping your day.
- Auto & Manual Priority: AI assigns `High`, `Medium`, or `Low` priority automatically, or lets you choose.
- Live Editable Table & PDF Export: Click any cell (`Time`, `Task`, `Priority`, `Location`, `Notes`) to edit directly and download a formatted PDF.

## How to Run Locally
1. Clone the repository and activate a virtual environment:
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt