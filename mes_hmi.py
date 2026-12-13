"""Compatibility entry point for the chair manufacturing execution system."""

from hmi import ChairLineHMI


if __name__ == "__main__":
    ChairLineHMI().mainloop()
