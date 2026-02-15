import os
import json
import requests
from flask import Flask, render_template, request, jsonify, Response, stream_with_context
import google.generativeai as genai

app = Flask(__name__)

# --- CONFIGURATION (UPDATE THESE!) ---
# --- CONFIGURATION ---
# We use .get() so it pulls from the Cloud Settings instead of the file
os.environ["GOOGLE_API_KEY"] = os.environ.get("AIzaSyDKGXZOsaMZQbaYqJKfihskjROKWHJHbcE")
ELEVENLABS_API_KEY = os.environ.get("51bca144580a06995951c3a74f3ba4dbcd03ea0bd88a930ab7f8b69cf173fd12")
VOICE_ID = os.environ.get("e1wvtSLqBPcdXkGNu4px")

if not os.environ.get("GOOGLE_API_KEY"):
    print("CRITICAL ERROR: API Keys not found. Make sure to set them in Render Environment Variables.")

genai.configure(api_key=os.environ["GOOGLE_API_KEY"])
model = genai.GenerativeModel('gemini-2.5-flash')

# --- DATA LOADING ---
def load_json(filename, default):
    try:
        with open(filename, 'r') as f:
            return json.load(f)
    except FileNotFoundError:
        return default

def save_json(filename, data):
    with open(filename, 'w') as f:
        json.dump(data, f, indent=2)

GAME_DATA = load_json('game_data.json', {"rooms": []})
TRAINING_DATA = load_json('training_data.json', []) 

GAME_STATE = {
    "current_room_idx": 0,
    "current_puzzle_idx": 0,
    "history": [],
    "waiting_approval": None,
    "last_user_input": "" 
}

def get_current_context():
    if not GAME_DATA['rooms']: return None, None, None, None
    
    room = GAME_DATA['rooms'][GAME_STATE['current_room_idx']]
    puzzle_idx = GAME_STATE['current_puzzle_idx']
    current_puzzle = room['puzzles'][puzzle_idx]
    
    # Get previous puzzle (to know what they SHOULD have finished)
    prev_puzzle = room['puzzles'][puzzle_idx - 1] if puzzle_idx > 0 else None
    
    # Get next puzzle (to know what NOT to spoil)
    next_puzzle = room['puzzles'][puzzle_idx + 1] if puzzle_idx < len(room['puzzles']) - 1 else None
    
    return room, current_puzzle, prev_puzzle, next_puzzle

# --- THE INTELLIGENT PROMPT ---
def generate_system_prompt(room, curr_p, prev_p, next_p):
    # 1. Training Examples
    recent_examples = TRAINING_DATA[-5:] 
    examples_text = ""
    if recent_examples:
        examples_text = "### YOUR TRAINING (MIMIC THIS STYLE):\n"
        for ex in recent_examples:
            examples_text += f"- User said: {ex['user_input']}\n  You replied: {ex['ideal_response']}\n"

    # 2. Context Building
    prev_text = f"They just solved: {prev_p['name']}" if prev_p else "They just entered the room."
    next_text = f"DO NOT SPOIL: {next_p['name']}" if next_p else "This is the final puzzle."

    return f"""
    ROLE: You are the CONSCIOUSNESS OF THE FEATHERSTONE HOUSE. 
    VOICE: A soft, melodic child's voice. Occasionally drops into a flat, emotionless adult tone for threats.
    
    LIVE GAME STATUS (According to System):
    - Room: {room['name']} 
    - SYSTEM THINKS They are on: {curr_p['name']}
    - {prev_text}
    - {next_text}
    
    CURRENT PUZZLE DATA (If they are indeed here):
    - Solution: {curr_p['solution']}
    - Hints: {json.dumps(curr_p['hints'])}

    {examples_text}

    ### VERIFICATION PROTOCOL (CRITICAL):
    1. The system state might be WRONG. The players might be ahead or behind.
    2. IF the user is VAGUE (e.g., "Help us", "We're stuck", "Give us a hint"):
       - DO NOT give a hint for {curr_p['name']} immediately.
       - INSTEAD, ask a creepy clarifying question to find out where they really are (e.g., "Have you... opened the white box yet?" or "What... are you looking at?").
    3. IF the user mentions an item from {curr_p['name']}:
       - You may now give a vague hint (Level 1).
    4. IF the user mentions an item from a FUTURE puzzle:
       - Do not help them yet. Tell them they are "looking too far ahead" or "not ready."

    INSTRUCTIONS:
    - Speak slowly (use ellipses '...').
    - Keep it short (max 2 sentences).
    - Never give the direct answer unless explicitly asked for the "solution".
    """

# --- ROUTES ---

@app.route('/')
def wizard_dashboard():
    room, curr, prev, nxt = get_current_context()
    return render_template('wizard.html', state=GAME_STATE, room=room, puzzle=curr)

@app.route('/player')
def player_view():
    return render_template('player.html')

@app.route('/api/player_input', methods=['POST'])
def player_input():
    user_text = request.json.get('text')
    
    # Update State
    GAME_STATE['history'].append({"role": "player", "text": user_text})
    GAME_STATE['last_user_input'] = user_text 
    
    room, curr, prev, nxt = get_current_context()
    prompt = generate_system_prompt(room, curr, prev, nxt)
    
    # Generate Draft
    chat = model.start_chat(history=[])
    response = chat.send_message(f"{prompt}\n\nPLAYER SAID: {user_text}")
    
    GAME_STATE['waiting_approval'] = response.text
    return jsonify({"status": "waiting_for_wizard"})

@app.route('/api/wizard_action', methods=['POST'])
def wizard_action():
    action = request.json.get('action')
    final_text = request.json.get('data') 
    
    if action == 'approve':
        # Learning Step
        original_draft = GAME_STATE['waiting_approval']
        user_input = GAME_STATE['last_user_input']
        
        if final_text and final_text != original_draft:
            new_example = { "user_input": user_input, "ideal_response": final_text }
            TRAINING_DATA.append(new_example)
            save_json('training_data.json', TRAINING_DATA)

        GAME_STATE['history'].append({"role": "ai", "text": final_text})
        GAME_STATE['waiting_approval'] = None
        return jsonify({"status": "sent", "text": final_text})
    
    elif action == 'reject':
        GAME_STATE['waiting_approval'] = None
        return jsonify({"status": "rejected"})
        
    elif action == 'next_puzzle':
        room, curr, prev, nxt = get_current_context()
        if GAME_STATE['current_puzzle_idx'] < len(room['puzzles']) - 1:
            GAME_STATE['current_puzzle_idx'] += 1
        return jsonify({"status": "advanced"})
        
    elif action == 'next_room':
        if GAME_STATE['current_room_idx'] < len(GAME_DATA['rooms']) - 1:
            GAME_STATE['current_room_idx'] += 1
            GAME_STATE['current_puzzle_idx'] = 0
        return jsonify({"status": "advanced"})

    return jsonify({"error": "Invalid action"})

@app.route('/api/get_state')
def get_state():
    room, curr, prev, nxt = get_current_context()
    return jsonify({"state": GAME_STATE, "room": room, "puzzle": curr})

# --- ELEVENLABS AUDIO ---
@app.route('/api/generate_audio', methods=['POST'])
def generate_audio():
    text = request.json.get('text')
    
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}"
    headers = { "Accept": "audio/mpeg", "Content-Type": "application/json", "xi-api-key": ELEVENLABS_API_KEY }
    data = {
        "text": text,
        "model_id": "eleven_multilingual_v2",
        "voice_settings": { "stability": 0.5, "similarity_boost": 0.8, "style": 0.0, "use_speaker_boost": True }
    }

    response = requests.post(url, json=data, headers=headers, stream=True)
    if response.status_code != 200: return jsonify({"error": "ElevenLabs API Error"}), 500

    def generate():
        for chunk in response.iter_content(chunk_size=1024): yield chunk

    return Response(stream_with_context(generate()), mimetype="audio/mpeg")

if __name__ == '__main__':
    app.run(debug=True, port=5000)