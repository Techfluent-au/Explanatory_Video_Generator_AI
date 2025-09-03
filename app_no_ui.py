import asyncio
import logging

# Import the core video generation logic
from video_generator import generate_and_combine_video

async def main_cli():
    """
    Command-line interface for the Explanatory Video Generator.
    """
    # Configure basic logging for CLI feedback
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

    print("--- Explanatory Video Generator (Command Line) ---")
    concept = input("Enter the concept for the video: ")

    if concept:
        print("\nGenerating video... This might take a few minutes. See logs for progress.")
        # Call the core logic, but without a UI feedback object.
        # The function will fall back to using the logging module.
        final_video_file = await generate_and_combine_video(concept, ui_feedback=None)

        if final_video_file:
            print(f"\nVideo generation complete! Output file: {final_video_file}")
        else:
            print("\nVideo generation process finished, but no final video was created. Please check the logs for errors.")
    else:
        print("No concept entered. Exiting.")

if __name__ == "__main__":
    # Use asyncio.run() to execute the async main function
    asyncio.run(main_cli())