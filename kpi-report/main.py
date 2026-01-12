from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

# from api import ftp_counter_router, kpi_router,counter_router,serial_wise_counter_router,file_watcher_router
from api import serial_wise_counter_router

# from services.daily_merge_scheduler import start_daily_merge_scheduler

# Global scheduler variable
# daily_merge_scheduler = None

# @asynccontextmanager
# async def lifespan(app: FastAPI):
#     # Startup: Start the daily merge scheduler
#     global daily_merge_scheduler
#     daily_merge_scheduler = start_daily_merge_scheduler()
#     yield
#     # Shutdown: Stop the scheduler
#     if daily_merge_scheduler:
#         daily_merge_scheduler.shutdown()

app = FastAPI(title="KPI Service")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# app.include_router(kpi_router.router)
# app.include_router(counter_router.router)
# app.include_router(ftp_counter_router.router)
app.include_router(serial_wise_counter_router.router)
# app.include_router(file_watcher_router.router)

@app.get("/")
def read_root():
    return {"Hello": "User"}