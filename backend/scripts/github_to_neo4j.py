"""Legacy script replaced by the authorized connector sync path."""

def main():
    raise SystemExit("Use the authenticated GitHub connector sync. "
                     "Unscoped graph ingestion cannot publish a canonical source projection.")


if __name__ == "__main__":
    main()
