from math_utils import divide_numbers
from logging_config import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)


def process_data(value):
    # This will crash if value is 0
    # The AI should use the graph to see how divide_numbers works
    logger.debug("process_data called with value=%s", value)
    try:
        result = divide_numbers(100, value)
        logger.info("process_data result for value=%s -> %s", value, result)
        return f"Result is: {result}"
    except Exception:
        logger.exception("Error while processing value: %s", value)
        raise


if __name__ == "__main__":
    # Potential Bug: value 0 is passed
    try:
        print(process_data(0))
    except Exception:
        logger.error("process_data failed in __main__", exc_info=True)
