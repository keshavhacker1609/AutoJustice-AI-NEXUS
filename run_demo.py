"""
AutoJustice Nexus — One-Click Demo Launcher
Seeds demo data + starts the server in a single command.

Run: python run_demo.py
"""
import sys
import os
import subprocess
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).parent / "backend"


def print_banner():
    print("\nAutoJustice Nexus: demo with sample cases")


def seed_demo_data():
    print("\n  Seeding demo data...")
    try:
        result = subprocess.run(
            [sys.executable, "demo_seed.py"],
            cwd=str(Path(__file__).parent),
            capture_output=True,
            text=True,
            timeout=30
        )
        if result.returncode == 0:
            for line in result.stdout.strip().split("\n"):
                if line.strip():
                    print(" ", line.strip())
        else:
            print("  Seed warning:", result.stderr[:200] if result.stderr else "Unknown error")
    except Exception as e:
        print(f"  Seed failed: {e} (continuing anyway)")


def print_urls():
    print("\n  Complaint form     http://localhost:8000")
    print("  Officer workspace  http://localhost:8000/login")
    print("  Sign in with the administrator account from backend/.env, or the password shown in the log.")
    print("  Press Ctrl+C to stop.\n")


def main():
    print_banner()
    seed_demo_data()
    print_urls()

    os.chdir(BACKEND_DIR)

    subprocess.run([
        sys.executable, "-m", "uvicorn",
        "main:app",
        "--reload",
        "--host", "127.0.0.1",
        "--port", "8000",
        "--log-level", "warning",  # Cleaner output for demo
    ])


if __name__ == "__main__":
    main()
