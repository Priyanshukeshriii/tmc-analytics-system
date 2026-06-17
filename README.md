# Traffic Turning Movement Count (TMC) System

This repository contains the full stack architecture for a Traffic Turning Movement Count (TMC) system, capable of vehicle detection, tracking, movement classification (Left/Right/Straight), and analytics.

## Tech Stack

* **Backend**: Python 3.11, FastAPI, SQLAlchemy
* **Computer Vision**: OpenCV, YOLOv11 (ultralytics), ByteTrack (supervision)
* **Frontend**: React, TypeScript, Vite
* **Database**: PostgreSQL
* **Deployment**: Docker & Docker Compose

## Quick Start

1. Clone the repository
2. Copy the environment variables template:
   ```bash
   cp .env.example .env
   ```
3. Start the application using Docker Compose:
   ```bash
   docker-compose up --build
   ```

4. Access the services:
   * **Frontend Dashboard**: [http://localhost:3000](http://localhost:3000)
   * **Backend API Docs**: [http://localhost:8000/docs](http://localhost:8000/docs)

## Project Structure

* `/backend` - FastAPI server, computer vision pipeline (YOLOv11, ByteTrack), database models.
* `/frontend` - React application to visualize turning movement counts in real-time.
* `docker-compose.yml` - Multi-container orchestration.
