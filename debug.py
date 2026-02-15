import google.generativeai as genai
import os

# --- PASTE YOUR KEY DIRECTLY BELOW ---
my_key = "AIzaSyDKGXZOsaMZQbaYqJKfihskjROKWHJHbcE"

genai.configure(api_key=my_key)

print("--- Testing API Connection ---")
try:
    print(f"Key being used ends in: ...{my_key[-4:]}")
    
    print("\n--- Listing Available Models ---")
    found_any = False
    for m in genai.list_models():
        if 'generateContent' in m.supported_generation_methods:
            print(f"FOUND: {m.name}")
            found_any = True
            
    if not found_any:
        print("ERROR: Connection successful, but no models found. Check Google Cloud permissions.")
    else:
        print("\nSUCCESS! Pick one of the names above (like 'models/gemini-pro') and put it in app.py")

except Exception as e:
    print(f"\nCRITICAL ERROR: {e}")