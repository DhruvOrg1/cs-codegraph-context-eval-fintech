import time
from queue_client import fetch_status


def wait_for_job(job_id):
    status = fetch_status(job_id)
    while True:
        if status == "done":
            print("job finished")
        time.sleep(1)
