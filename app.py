import asyncio
import os
import streamlit as st

# Import the core video generation logic
from video_generator import generate_and_combine_video

def main():
    """
    Streamlit UI for the Explanatory Video Generator.
    """
    st.title("Explanatory Video Generator")
    st.write("Enter a concept, and we'll generate a short animated video explaining it.")

    concept = st.text_input("Enter the concept for the video:", placeholder="e.g., 'The Pythagorean Theorem'")

    if st.button("Generate Video"):
        if concept:
            with st.spinner("Generating video... This might take a few minutes."):
                # The generate_and_combine_video function now handles all the core logic.
                # We pass `st` as the ui_feedback object so that the function can
                # post updates directly to the Streamlit interface.
                final_video_file = asyncio.run(generate_and_combine_video(concept, ui_feedback=st))

            if final_video_file and os.path.exists(final_video_file):
                st.video(final_video_file)
                # Provide a download button
                with open(final_video_file, "rb") as file:
                    st.download_button(
                        label="Download Video",
                        data=file,
                        file_name=os.path.basename(final_video_file),
                        mime="video/mp4"
                    )
            elif final_video_file:
                # This case might occur if the file was created but then deleted,
                # or if the path is incorrect. The function should have logged this.
                st.error("Error: The final video file could not be found, although the generation process reported a success.")
            else:
                # This case means the generation process was completed but no video was created.
                # The function should have already displayed warnings or errors.
                st.info("Video generation process finished. See messages above for details.")
        else:
            st.warning("Please enter a concept to generate a video.")

if __name__ == "__main__":
    main()