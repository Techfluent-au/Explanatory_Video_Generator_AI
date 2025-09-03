import os
import shutil
import subprocess
import tempfile
from typing import List, Optional
import logging
import re

from moviepy.editor import concatenate_videoclips, VideoFileClip
from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.models.gemini import GeminiModel
from pydantic_ai.providers.google_gla import GoogleGLAProvider
from config import api_key
import nest_asyncio

nest_asyncio.apply()

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# --- LLM and Agent Configuration ---

try:
    gemini_llm = GeminiModel(
        'gemini-2.0-flash', provider=GoogleGLAProvider(api_key=api_key)
    )
except Exception as e:
    logging.error(f"Failed to initialize GeminiModel: {e}")
    # Handle the error gracefully, maybe by setting gemini_llm to None
    # and checking for it before use.
    gemini_llm = None


class ChapterDescription(BaseModel):
    """Describes a chapter in the video."""
    title: str = Field(description="Title of the chapter.")
    explanation: str = Field(description="Detailed explanation of the chapter's content, including how Manim should visualize it. Be very specific with Manim instructions, including animations, shapes, positions, colors, and timing. Include LaTeX for mathematical formulas. Specify scene transitions. Example: 'Create a number line. Animate a point moving along the number line to illustrate addition. Use Transform to show the equation changing. Transition to a new Scene.'")

class VideoOutline(BaseModel):
    """Describes the outline of the video."""
    title: str = Field(description="Title of the entire video.")
    chapters: List[ChapterDescription] = Field(description="List of chapters in the video.")

class ManimCode(BaseModel):
    """Describes the Manim code for a chapter."""
    code: str = Field(description="Complete Manim code for the chapter. Include all necessary imports. The code should create a single scene. Add comments to explain the code. Do not include any comments that are not valid Python comments. Ensure the code is runnable.")

outline_agent = Agent(
    model=gemini_llm,
    result_type=VideoOutline,
    system_prompt="""
    You are a video script writer. Your job is to create a clear and concise outline for an educational video explaining a concept.
    The video should have a title and a list of chapters (maximum 3). Each chapter should have a title and a detailed explanation.
    The explanation should be very specific about how the concept should be visualized using Manim. Include detailed instructions
    for animations, shapes, positions, colors, and timing. Use LaTeX for mathematical formulas. Specify scene transitions.
    Do not include code, only explanations.
    """
)

manim_agent = Agent(
    model=gemini_llm,
    result_type=ManimCode,
    system_prompt="""
    You are a Manim code generator. Your job is to create Manim code for a single chapter of a video, given a detailed explanation of the chapter's content and how it should be visualized.
    The code should be complete and runnable. Include all necessary imports. The code should create a single scene. Add comments to explain the code.
    Do not include any comments that are not valid Python comments. Ensure the code is runnable. Do not include any text outside of the code block.
    """
)

code_fixer_agent = Agent(
    model=gemini_llm,
    result_type=ManimCode,
    system_prompt="""
    You are a Manim code debugging expert. You will receive Manim code that failed to execute and the error message.
    Your task is to analyze the code and the error, identify the issue, and provide corrected, runnable Manim code.
    Ensure the corrected code addresses the error and still aims to achieve the visualization described in the original code.
    Include all necessary imports and ensure the code creates a single scene. Add comments to explain the changes you made.
    Do not include any comments that are not valid Python comments. Ensure the code is runnable. Do not include any text outside of the code block.
    """
)

# --- Core Functions ---

def generate_manim_code(chapter_description: ChapterDescription) -> str:
    """Generates initial Manim code for a single chapter."""
    logging.info(f"Generating Manim code for chapter: {chapter_description.title}")
    result = manim_agent.run_sync(f"title: {chapter_description.title}. Explanation: {chapter_description.explanation}")
    return result.data.code

def fix_manim_code(error: str, current_code: str) -> str:
    """Attempts to fix the Manim code that resulted in an error."""
    logging.info(f"Attempting to fix Manim code due to error: {error}")
    result = code_fixer_agent.run_sync(f"Error: {error}\nCurrent Code: {current_code}")
    return result.data.code

def generate_video_outline(concept: str) -> VideoOutline:
    """Generates the video outline."""
    logging.info(f"Generating video outline for concept: {concept}")
    result = outline_agent.run_sync(concept)
    return result.data

def create_video_from_code(code: str, chapter_number: int) -> Optional[str]:
    """Creates a video from Manim code and returns the video file path."""
    temp_dir = tempfile.mkdtemp()
    temp_file_path = os.path.join(temp_dir, "temp_manim_scene.py")

    with open(temp_file_path, "w") as temp_file:
        temp_file.write(code)

    # Extract the scene class name from the code
    match = re.search(r"class\s+(\w+)\(Scene\):", code)
    if not match:
        logging.error(f"Could not extract class name from Manim code for chapter {chapter_number}")
        return None
    class_name = match.group(1)

    try:
        # Run Manim using subprocess
        command = [
            "manim", temp_file_path, class_name,
            "-ql",
            "--media_dir", temp_dir, # Output media to our temp dir
            "--disable_caching"
        ]
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        stdout, stderr = process.communicate(timeout=120)

        if process.returncode != 0:
            error_msg = f"Manim execution failed for chapter {chapter_number}:\n{stderr}"
            logging.error(error_msg)
            raise subprocess.CalledProcessError(process.returncode, command, output=stdout, stderr=stderr)

        # Manim saves the video file in media/videos/<script_name_no_ext>/<quality>/<scene_name>.mp4
        # Since we control the temp_dir, the path is more predictable.
        video_file_path = os.path.join(temp_dir, "videos", "temp_manim_scene", "480p15", f"{class_name}.mp4")

        if os.path.exists(video_file_path):
            logging.info(f"Manim execution successful for chapter {chapter_number}.")
            return video_file_path
        else:
            logging.error(f"Manim output video not found at expected path: {video_file_path}")
            logging.error(f"Manim stdout: {stdout}")
            logging.error(f"Manim stderr: {stderr}")
            return None

    except subprocess.TimeoutExpired:
        logging.error(f"Manim process timed out for chapter {chapter_number}.")
        if process:
            process.kill()
        raise
    except FileNotFoundError:
        logging.error("Error: The 'manim' command was not found. Ensure Manim is installed and in your system's PATH.")
        raise
    except Exception as e:
        logging.error(f"An unexpected error occurred in create_video_from_code: {e}")
        return None


async def generate_and_combine_video(concept: str, ui_feedback=None):
    """
    Generates a video explanation for a given concept.

    :param concept: The concept to explain.
    :param ui_feedback: An optional callback object (like Streamlit's `st`)
                        to provide user-facing feedback.
    """
    if not gemini_llm:
        logging.error("Gemini LLM is not initialized. Aborting video generation.")
        if ui_feedback:
            ui_feedback.error("AI model not configured. Please check API key.")
        return None

    logging.info(f"Generating video for concept: {concept}")
    try:
        outline = generate_video_outline(concept)
    except Exception as e:
        logging.error(f"Failed to generate video outline: {e}")
        if ui_feedback:
            ui_feedback.error(f"Failed to generate video outline: {e}")
        return None

    logging.info(f"Video outline: {outline}")

    video_files = []
    temp_dirs = []

    for i, chapter in enumerate(outline.chapters):
        chapter_num = i + 1
        logging.info(f"Processing chapter {chapter_num}: {chapter.title}")
        manim_code = generate_manim_code(chapter)
        logging.debug(f"Generated Manim code for chapter {chapter_num}:\n{manim_code}")

        success = False
        attempts = 0
        max_attempts = 2

        while attempts < max_attempts and not success:
            video_file = None
            try:
                video_file = create_video_from_code(manim_code, chapter_num)
                if video_file:
                    video_files.append(video_file)
                    temp_dirs.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(video_file))))) # Get the root temp dir
                    logging.info(f"Video file created for chapter {chapter_num}: {video_file}")
                    success = True
                else:
                    raise ValueError("create_video_from_code returned None")

            except Exception as e:
                attempts += 1
                logging.error(f"Manim execution failed for chapter {chapter_num} (Attempt {attempts}): {e}")
                if ui_feedback:
                    ui_feedback.warning(f"Failed to generate video for chapter {chapter_num}. Retrying...")

                if attempts < max_attempts:
                    logging.info("Attempting to fix the code...")
                    error_context = f"Error: {e}\nFailed Code:\n{manim_code}"
                    manim_code = fix_manim_code(error_context, manim_code)
                    logging.debug(f"Fixed Manim code (Attempt {attempts}):\n{manim_code}")
                else:
                    logging.error(f"Failed to generate video for chapter {chapter_num} after {max_attempts} attempts. Skipping.")
                    if ui_feedback:
                        ui_feedback.error(f"Failed to generate video for chapter {chapter_num} after multiple attempts. Skipping.")

        if not success:
            continue

    # Combine the video files
    final_video_path = None
    if video_files:
        logging.info("Combining video files...")
        try:
            clips = [VideoFileClip(vf) for vf in video_files if os.path.exists(vf)]
            if clips:
                final_video_path = "final_video.mp4"
                final_clip = concatenate_videoclips(clips)
                final_clip.write_videofile(final_video_path, codec="libx264", audio_codec="aac")
                final_clip.close()
                logging.info(f"Final video created: {final_video_path}")
                if ui_feedback:
                    ui_feedback.success("Video generation complete!")
            else:
                logging.warning("No valid video files to combine.")
                if ui_feedback:
                    ui_feedback.warning("No valid video files were generated.")
        except Exception as e:
            logging.error(f"Error combining video files: {e}")
            if ui_feedback:
                ui_feedback.error(f"Error combining video files: {e}")
        finally:
            # Clean up intermediate video files and directories
            for d in set(temp_dirs):
                try:
                    if os.path.exists(d):
                        shutil.rmtree(d)
                        logging.info(f"Deleted temporary directory: {d}")
                except Exception as e:
                    logging.error(f"Error deleting temporary directory {d}: {e}")
    else:
        logging.warning("No video files were generated.")
        if ui_feedback:
            ui_feedback.warning("No video files were generated.")

    return final_video_path
