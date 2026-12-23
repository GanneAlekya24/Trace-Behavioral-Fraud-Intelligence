import os

os.environ["JWT_SECRET"] = "only-for-tests-" * 3  # set before app.settings is imported
