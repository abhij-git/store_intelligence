import argparse
import json
import requests
import sys

def emit_events(events_file: str, api_url: str):
    """
    Reads JSON lines from events_file, batches them in chunks of 500,
    and sends them to the store intelligence API events ingest endpoint.
    """
    print(f"Reading events from {events_file}...")
    events = []
    try:
        with open(events_file, "r") as f:
            for line in f:
                if line.strip():
                    events.append(json.loads(line))
    except FileNotFoundError:
        print(f"Error: Events file not found at {events_file}")
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(f"Error: Failed to parse JSON lines from file: {e}")
        sys.exit(1)

    total_events = len(events)
    if total_events == 0:
        print("No events found to emit.")
        return

    print(f"Found {total_events} events. Ingesting in batches of up to 500...")
    
    batch_size = 500
    successes = 0
    failures = 0
    duplicates = 0
    
    # Process in batches
    for i in range(0, total_events, batch_size):
        batch = events[i:i + batch_size]
        print(f"Sending batch {i//batch_size + 1} ({len(batch)} events) to {api_url}...")
        try:
            response = requests.post(api_url, json=batch, headers={"Content-Type": "application/json"})
            if response.status_code in (200, 207):
                res_data = response.json()
                successes += res_data.get("success_count", 0)
                duplicates += res_data.get("duplicate_count", 0)
                failures += res_data.get("failed_count", 0)
                print(f"Batch response: Successes={res_data.get('success_count')}, Duplicates={res_data.get('duplicate_count')}, Failures={res_data.get('failed_count')}")
                if res_data.get("errors"):
                    print(f"Batch had {len(res_data['errors'])} errors. Example: {res_data['errors'][0]}")
            else:
                print(f"Failed to ingest batch. Server returned status code {response.status_code}")
                print(response.text)
                failures += len(batch)
        except Exception as e:
            print(f"Error sending request: {e}")
            failures += len(batch)

    print("\nIngestion Summary:")
    print(f"Total processed: {total_events}")
    print(f"Successful inserts: {successes}")
    print(f"Deduplicated/Skipped: {duplicates}")
    print(f"Failed events: {failures}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ingest events client")
    parser.add_argument("--file", default="data/emitted_events.jsonl", help="Path to JSONL events log file")
    parser.add_argument("--url", default="http://localhost:8000/events/ingest", help="FastAPI events ingest endpoint URL")
    args = parser.parse_args()

    emit_events(args.file, args.url)
