import os


# Keep the regular regression suite offline even when the repository has a .env.
os.environ["AGENT_MODEL_PROVIDER"] = "fake"
