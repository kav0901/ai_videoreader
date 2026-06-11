import streamlit as st
from youtube_transcript_api import YouTubeTranscriptApi
import yt_dlp
import os
import time
from google import genai
from fpdf import FPDF

# --- Initialize the AI Client ---
# REPLACE "YOUR_API_KEY" WITH YOUR ACTUAL KEY
client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])

# --- HELPER FUNCTIONS (DATA EXTRACTORS) ---
def get_youtube_transcript(video_id):
    try:
        transcript_list = YouTubeTranscriptApi.list_transcripts(video_id)
        for transcript in transcript_list:
            return " ".join([item['text'] for item in transcript.fetch()])
    except Exception:
        return None

def extract_audio(video_url):
    """Attempt 2 (Fallback): Downloads a temporary audio stream safely."""
    # We force yt-dlp to look for 'm4a' first, which avoids the .NA error
    ydl_opts = {
        'format': 'm4a/bestaudio/best', 
        'outtmpl': 'temp_audio.%(ext)s', 
        'quiet': True,
        'no_warnings': True,
        'noplaylist': True
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(video_url, download=True)
            file_path = ydl.prepare_filename(info)
            
            # Safety Check: Verify the file actually saved to the computer!
            if os.path.exists(file_path):
                return file_path
            return None
    except Exception:
        # If yt-dlp completely fails, return None so the app doesn't crash
        return None

# --- PROMPT GENERATOR LOGIC ---
def get_final_prompt(mode, audience, custom):
    if mode == "Summarize the main points":
        return "Analyze this video and summarize the core concepts in clear bullet points."
    elif mode == "Elaborate in high detail":
        return "Analyze this video and provide a highly detailed, extensive elaboration."
    elif mode == "Create Study Notes":
        return f"Analyze this video and create highly engaging, well-structured study notes tailored for a {audience} level."
    elif mode == "Analyze a Movie / Podcast":
        return "Analyze this media and provide a comprehensive summary, including key themes and notable moments."
    elif mode == "Custom Action...":
        return f"Analyze this video and strictly follow this user instruction: {custom}"

# 1. Page Configuration
st.set_page_config(page_title="AI Video Analyst", layout="wide")
hide_menu_style = """
    <style>
    /* Hide the Deploy Button using its new internal ID */
    [data-testid="stAppDeployButton"] {display: none !important;}
    
    /* Hide the Three Dots Menu and top toolbar */
    [data-testid="stToolbar"] {visibility: hidden !important;}
    #MainMenu {visibility: hidden !important;}
    </style>
"""
st.markdown(hide_menu_style, unsafe_allow_html=True)
st.title("🧠 Ultimate AI Video Analyst")
st.subheader("Configuration")

# 2. Dynamic Output Preferences
output_mode = st.selectbox(
    "What should the AI do with this video?", 
    ["Summarize the main points", "Elaborate in high detail", "Create Study Notes", "Analyze a Movie / Podcast", "Custom Action..."]
)

# 3. Conditional UI Logic
target_audience = ""
custom_prompt = ""

if output_mode == "Create Study Notes":
    target_audience = st.selectbox("For what education level?", ["Primary School", "High School", "College / University"])
elif output_mode == "Custom Action...":
    custom_prompt = st.text_input("Type your exact request:")

# 4. The Input UI (Tabs)
st.write("---")
tab1, tab2 = st.tabs(["🔗 Paste YouTube Link", "📁 Upload Video File"])

with tab1:
    video_url = st.text_input("Paste YouTube Link Here:")
    if st.button("Process Link"):
        if video_url:
            final_prompt = get_final_prompt(output_mode, target_audience, custom_prompt)
            video_id = video_url.split("v=")[-1].split("&")[0]
            
            with st.spinner("Step 1: Extracting Subtitles..."):
                transcript = get_youtube_transcript(video_id)
                
            if transcript:
                with st.spinner("Step 2: Subtitles found! AI is analyzing..."):
                    response = client.models.generate_content(
                        model='gemini-2.5-flash',
                        contents=[final_prompt, f"Transcript Context:\n{transcript}"]
                    )
                    st.success("Analysis Complete!")
                    st.write(response.text)
            else:
                st.warning("No subtitles found. Falling back to Audio...")
                with st.spinner("Step 2: Ripping audio stream..."):
                    audio_path = extract_audio(video_url)
                with st.spinner("Step 3: AI is listening..."):
                    audio_blob = client.files.upload(file=audio_path)
                    response = client.models.generate_content(
                        model='gemini-2.5-flash',
                        contents=[final_prompt, audio_blob]
                    )
                    st.success("Analysis Complete!")
                    st.write(response.text)
                    pdf = FPDF()
                    pdf.add_page()
                    pdf.set_font("Arial", size=11)
                        
                        # We clean the text so emojis/Hindi don't crash the PDF builder
                    clean_text = response.text.encode('latin-1', 'replace').decode('latin-1')
                    pdf.multi_cell(0, 8, txt=clean_text)
                        
                        # Save the PDF temporarily to your hard drive
                    temp_pdf_path = "temp_analysis.pdf"
                    pdf.output(temp_pdf_path)
                        
                        # Read the real PDF file into the download button
                    with open(temp_pdf_path, "rb") as f:
                        pdf_bytes = f.read()
                            
                    st.download_button(
                        label="📄 Download as PDF",
                        data=pdf_bytes,
                        file_name="AI_Video_Analysis.pdf",
                        mime="application/pdf"
                    )
                    os.remove(audio_path)
                    client.files.delete(name=audio_blob.name)

# --- STEP 5: DIRECT FILE UPLOAD LOGIC ---
with tab2:
    uploaded_file = st.file_uploader("Upload a video file from your computer", type=["mp4", "mov", "avi", "mkv"])
    if st.button("Process Direct Upload"):
        if uploaded_file:
            final_prompt = get_final_prompt(output_mode, target_audience, custom_prompt)
            
            # 1. Save the file temporarily to your laptop
            temp_path = f"temp_{uploaded_file.name}"
            with open(temp_path, "wb") as f:
                f.write(uploaded_file.read())
                
            with st.spinner("Uploading heavy video to AI Servers..."):
                # 2. Upload to Google's servers
                video_blob = client.files.upload(file=temp_path)
                
            with st.spinner("Processing video frames and audio... (This takes a moment)"):
                # 3. Wait for Google to process the video
                while video_blob.state.name == "PROCESSING":
                    time.sleep(5)
                    video_blob = client.files.get(name=video_blob.name)
                    
            if video_blob.state.name == "FAILED":
                st.error("Video processing failed.")
            else:
                with st.spinner("Watching video and generating your document..."):
                    # 4. Ask the AI to watch it
                    try:
                        response = client.models.generate_content(
                            model='gemini-2.5-flash',
                            contents=[final_prompt, video_blob]
                        )
                        st.success("Analysis Complete!")
                        st.write(response.text)
                        # --- GENERATE REAL PDF LOGIC ---
                        pdf = FPDF()
                        pdf.add_page()
                        pdf.set_font("Arial", size=11)
                        
                        # We clean the text so emojis/Hindi don't crash the PDF builder
                        clean_text = response.text.encode('latin-1', 'replace').decode('latin-1')
                        pdf.multi_cell(0, 8, txt=clean_text)
                        
                        # Save the PDF temporarily to your hard drive
                        temp_pdf_path = "temp_analysis.pdf"
                        pdf.output(temp_pdf_path)
                        
                        # Read the real PDF file into the download button
                        with open(temp_pdf_path, "rb") as f:
                            pdf_bytes = f.read()
                            
                        st.download_button(
                            label="📄 Download as PDF",
                            data=pdf_bytes,
                            file_name="AI_Video_Analysis.pdf",
                            mime="application/pdf"
                        )
                        
                        # Clean up the temporary PDF from your computer
                        os.remove(temp_pdf_path)
                    
                    except Exception as e:
                        st.error("Google's servers are currently experiencing high traffic! Please wait 30 seconds and try again.")
            
            # 5. Clean up both your laptop and Google's servers!
            os.remove(temp_path)
            client.files.delete(name=video_blob.name)