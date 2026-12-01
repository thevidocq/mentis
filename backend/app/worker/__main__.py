"""Start the ingestion worker:  python -m app.worker"""

import logging

from rq import Worker

from app.services.jobs import MAINTENANCE, QUEUE, redis_connection
from app.worker import maintenance, tasks


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    tasks.recover_interrupted()  # a job this worker's predecessor left half done
    maintenance.start()
    # Queues in order of priority: an upload never waits behind a whole reprocessing or reindex.
    Worker([QUEUE, MAINTENANCE], connection=redis_connection()).work(with_scheduler=False)


if __name__ == "__main__":
    main()
