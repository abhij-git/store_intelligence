#!/bin/bash
# Exit immediately if a command exits with a non-zero status
set -e

# Base directories
BASE_DIR="$(cd "$(dirname "$0")/.." && pwd)"
DATA_DIR="$BASE_DIR/data"
PIPELINE_DIR="$BASE_DIR/pipeline"
VENV_PYTHON="$BASE_DIR/venv/bin/python3"

# Default configuration
STORE_ID="STORE_BLR_002"
API_URL="http://localhost:8000/events/ingest"
SIMULATE=false
FRAME_SKIP=15

# Parse arguments
while [[ "$#" -gt 0 ]]; do
    case $1 in
        --store) STORE_ID="$2"; shift ;;
        --url) API_URL="$2"; shift ;;
        --simulate) SIMULATE=true ;;
        --frame_skip) FRAME_SKIP="$2"; shift ;;
        *) echo "Unknown parameter passed: $1"; exit 1 ;;
    esac
    shift
done

echo "=========================================================="
echo "Starting Store Intelligence Video Analytics Pipeline"
echo "Store: $STORE_ID"
echo "API URL: $API_URL"
echo "Simulation mode: $SIMULATE"
echo "Frame skip: $FRAME_SKIP"
echo "=========================================================="

# Create temporary events file
OUTPUT_EVENTS="$DATA_DIR/emitted_events.jsonl"
rm -f "$OUTPUT_EVENTS"
touch "$OUTPUT_EVENTS"

# Function to run detection on a camera clip
run_camera_detection() {
    local video_file="$1"
    local camera_name="$2"
    
    if [ -f "$video_file" ]; then
        echo "Processing camera $camera_name from video $video_file..."
        if [ "$SIMULATE" = true ]; then
            $VENV_PYTHON "$PIPELINE_DIR/detect.py" \
                --video "$video_file" \
                --camera "$camera_name" \
                --store "$STORE_ID" \
                --output "$OUTPUT_EVENTS" \
                --frame_skip "$FRAME_SKIP" \
                --simulate
        else
            $VENV_PYTHON "$PIPELINE_DIR/detect.py" \
                --video "$video_file" \
                --camera "$camera_name" \
                --store "$STORE_ID" \
                --output "$OUTPUT_EVENTS" \
                --frame_skip "$FRAME_SKIP"
        fi
    else
        echo "Warning: Video file not found at $video_file. Skipping."
    fi
}

# Standard Store 1 Setup
if [ "$STORE_ID" = "STORE_BLR_002" ] || [ "$STORE_ID" = "ST1008" ] || [ "$STORE_ID" = "ST1076" ]; then
    echo "Processing Store 1 footage..."
    run_camera_detection "$DATA_DIR/Store 1/CAM 3 - entry.mp4" "CAM_ENTRY_01"
    run_camera_detection "$DATA_DIR/Store 1/CAM 1 - zone.mp4" "CAM_ZONE_01"
    run_camera_detection "$DATA_DIR/Store 1/CAM 2 - zone.mp4" "CAM_ZONE_02"
    run_camera_detection "$DATA_DIR/Store 1/CAM 5 - billing.mp4" "CAM_BILLING_01"
fi

# Standard Store 2 Setup
if [ "$STORE_ID" = "STORE_MUM_001" ] || [ "$STORE_ID" = "ST2002" ]; then
    echo "Processing Store 2 footage..."
    run_camera_detection "$DATA_DIR/Store 2/entry 1.mp4" "CAM_ENTRY_01"
    run_camera_detection "$DATA_DIR/Store 2/entry 2.mp4" "CAM_ENTRY_02"
    run_camera_detection "$DATA_DIR/Store 2/zone.mp4" "CAM_ZONE_01"
    run_camera_detection "$DATA_DIR/Store 2/billing_area.mp4" "CAM_BILLING_01"
fi

echo "All camera processing completed."
echo "Ingesting generated events log into the Store Intelligence API..."

# Send the events to the API
$VENV_PYTHON "$PIPELINE_DIR/emit.py" --file "$OUTPUT_EVENTS" --url "$API_URL"

echo "Pipeline script execution finished successfully!"
echo "=========================================================="
