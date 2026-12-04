import folium
import pandas as pd
import requests
import streamlit as st
from streamlit_folium import st_folium
from datetime import date
from html import escape

FIRE_SERVICE_URL = "https://geoserver.cwfif.nrcan.gc.ca/geoserver/ows"
FIRST_AVAILABLE_DATE = date(2010, 8, 16)  #earliest date offered by the API
ALBERTA_AGENCY_CODE = "AB"

STATUS_LABELS = ["Out of Control", "Being Held", "Under Control", "Unknown"]  #used in filter
STATUS_NAMES = {
    "OOC": "Out of Control",
    "OC": "Out of Control",
    "BH": "Being Held",
    "UC": "Under Control",
}
STATUS_COLOURS = {
    "Out of Control": "#d73027",
    "Being Held": "#f28e2b",
    "Under Control": "#2e8b57",
    "Unknown": "#6c757d",
}
CAUSE_NAMES = {
    "H": "Human-caused",
    "L": "Lightning",
    "N": "Natural",
    "U": "Undetermined",
}
REGION_NAMES = {
    "CWF": "Calgary",
    "EWF": "Edson",
    "GWF": "Grande Prairie",
    "HWF": "High Level",
    "LWF": "Lac La Biche",
    "MWF": "Fort McMurray",
    "PWF": "Peace River",
    "RWF": "Rocky Mountain House",
    "SWF": "Slave Lake",
    "WWF": "Whitecourt",
}

#This is a small, invented dataset, and allows the app to run when the live service cant be reached
DEMO_FEATURES = [
    {
        "geometry": {"coordinates": [-115.741, 57.238]},
        "properties": {
            "agency_code": "AB", "agency_fire_id": "HWF-042-2023", "region_code": "HWF",
            "fire_size": 1200.5, "stage_of_control_status": "OOC", "percent_contained": 0,
            "national_fire_cause": "U", "status_date": "2023-05-18T14:00:00Z",
        },
    },
    {
        "geometry": {"coordinates": [-111.102, 54.740]},
        "properties": {
            "agency_code": "AB", "agency_fire_id": "LWF-015-2023", "region_code": "LWF",
            "fire_size": 345.2, "stage_of_control_status": "BH", "percent_contained": 55,
            "national_fire_cause": "H", "status_date": "2023-05-18T18:00:00Z",
        },
    },
    {
        "geometry": {"coordinates": [-114.220, 56.010]},
        "properties": {
            "agency_code": "AB", "agency_fire_id": "SWF-087-2023", "region_code": "SWF",
            "fire_size": 89.0, "stage_of_control_status": "UC", "percent_contained": 100,
            "national_fire_cause": "L", "status_date": "2023-05-18T18:00:00Z",
        },
    },
    #This one is the same as the first fire, but from 4 hours later and bigger, to demonstrate the updates feature
    {
        "geometry": {"coordinates": [-115.741, 57.238]},
        "properties": {
            "agency_code": "AB", "agency_fire_id": "HWF-042-2023", "region_code": "HWF",
            "fire_size": 2100.0, "stage_of_control_status": "OOC", "percent_contained": 0,
            "national_fire_cause": "U", "status_date": "2023-05-18T18:00:00Z",
        },
    },
    {
        "geometry": {"coordinates": [-118.330, 55.560]},
        "properties": {
            "agency_code": "AB", "agency_fire_id": "GWF-011-2023", "region_code": "GWF",
            "fire_size": 672.8, "stage_of_control_status": "BH", "percent_contained": 40,
            "national_fire_cause": "U", "status_date": "2023-05-18T18:00:00Z",
        },
    },
]


@st.cache_data(ttl=900, show_spinner=False)  #This caches the data for 15 minutes/900 seconds
def get_live_fires(selected_date):
    """Downloads the raw Alberta fire records for one day from CWFIS. Returns the list of raw records.
    Cached for 15 minutes. Raises an error if the server fails or sends back something unexpected."""
    day_start = f"{selected_date.isoformat()}T00:00:00Z"
    day_end = f"{selected_date.isoformat()}T23:59:59Z"
    parameters = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": "public:cwfif_national_activefires",
        "outputFormat": "application/json",
        "srsName": "EPSG:4326",
        #Each fire is stored as several "records" (versions), each valid from record_start to record_end
        #This asks for every record that was valid at some point during the chosen UTC day
        "CQL_FILTER": (
            f"agency_code = '{ALBERTA_AGENCY_CODE}' AND "
            f"record_start <= '{day_end}' AND record_end >= '{day_start}'"
        ),
    }
    response = requests.get(FIRE_SERVICE_URL, params=parameters, timeout=20)
    response.raise_for_status()  #incase server replies with an error code
    payload = response.json()

    if "features" not in payload:
        raise ValueError("The wildfire service returned an unexpected response.")

    return payload["features"]


def to_number(value):
    """Return a non-negative number, or None when the source did not report one."""
    try:
        number = float(value)
        return number if number >= 0 else None  #The source uses -1 to mean "not reported", so negatives become None
    except (TypeError, ValueError):
        return None


def status_name(status_code):
    """Translate short CWFIS stage-of-control codes into readable labels."""
    return STATUS_NAMES.get(str(status_code).upper(), "Unknown")


def cause_name(cause_code):
    """Translate the source's one-letter cause code for display."""
    code = str(cause_code or "").upper()
    return CAUSE_NAMES.get(code, f"Not reported ({code})") if code else "Not reported"


def region_name(region_code):
    """Turn a code like 'SWF' into 'Slave Lake'. Codes that aren't in the dict become 'Other (CODE)',
    and a blank code becomes 'Unknown'."""
    code = str(region_code or "").upper()
    if code in REGION_NAMES:
        return REGION_NAMES[code]
    elif not code:
        return "Unknown"
    else:
        return f"Other ({code})"


def clean_fire_data(features):
    """Turn the raw server records into simple dictionaries, one per record.
    Skips anything that isn't Alberta or has no usable location."""
    fires = []

    for feature in features:
        properties = feature.get("properties", {})  #properties contains all the main data

        #filtering for Alberta only again just incase, and also skips records with no properties at all
        if properties.get("agency_code") != ALBERTA_AGENCY_CODE:
            continue

        #incase .get("geometry") returns None, then it'll default to {}, preventing an exception
        coordinates = (feature.get("geometry") or {}).get("coordinates", []);
        latitude = properties.get("latitude");
        longitude = properties.get("longitude");

        if latitude is None or longitude is None:
            if len(coordinates) < 2:
                continue
            #GeoJSON geometry coordinates are longitude first, then latitude
            longitude, latitude = coordinates[0], coordinates[1]

        try:
            latitude = float(latitude)
            longitude = float(longitude)
        except (TypeError, ValueError):
            continue  #without coordinates, we cannot even work with the fire, so it's scrapped

        raw_date = properties.get("status_date")
        fires.append(
            {
                "fire_id": properties.get("agency_fire_id") or properties.get("national_fire_id", "Unknown"),
                "region": region_name(properties.get("region_code")),
                "status": status_name(properties.get("stage_of_control_status")),
                "hectares": to_number(properties.get("fire_size")),
                "contained": to_number(properties.get("percent_contained")),
                "cause": cause_name(properties.get("national_fire_cause", "")),
                #'2023-05-18T14:00:00Z' becomes '2023-05-18 14:00 UTC'
                "status_date": raw_date.replace("T", " ")[:16] + " UTC" if raw_date else "Not reported",
                "latitude": latitude,
                "longitude": longitude,
            }
        )

    return fires


def group_fires(fires):
    """Group records by fire ID. Returns {fire_id: [that fire's records, oldest first]}."""
    fires_by_id = {}
    for fire in fires:
        fire_id = fire["fire_id"]
        if fire_id not in fires_by_id:
            fires_by_id[fire_id] = []
        fires_by_id[fire_id].append(fire)
    for updates in fires_by_id.values():
        updates.sort(key=lambda update: update["status_date"])  #Sort by older dates&times first
    return fires_by_id


def show_metrics(fires):
    """Display summary cards for the fires currently visible on the map."""
    total_hectares = sum(fire["hectares"] or 0 for fire in fires)
    out_of_control = sum(fire["status"] == "Out of Control" for fire in fires)

    total_column, area_column, status_column = st.columns(3)
    total_column.metric("Fires displayed", len(fires))
    area_column.metric("Total area", f"{total_hectares:,.1f} ha")  #round to 1 decimal and add commas
    status_column.metric("Out of control", out_of_control)


def get_latest_fires(fires_by_id):
    """Make one dictionary per fire from its newest record. 
    Adds 'updates' (how many earlier records there are) and 'history' (those earlier records, oldest first)."""
    latest_fires = []
    for updates in fires_by_id.values():
        newest = updates[-1].copy()  #the newest update; copy so the original isn't changed
        newest["updates"] = len(updates) - 1  #how many earlier updates there were, not including the latest
        newest["history"] = updates[:-1]
        latest_fires.append(newest)
    return latest_fires


def make_map(fires):
    """Create the Alberta map and add a coloured circle marker for every fire"""
    wildfire_map = folium.Map(
        location=[55.5, -114.0],  #Centered on 'Berta
        zoom_start=5,
        #OpenStreetMap's standard tiles do not require an API key
        tiles="OpenStreetMap",
        control_scale=True,
    )

    for fire in fires:
        area_text = f"{fire['hectares']:,.2f} ha" if fire["hectares"] is not None else "Not reported"
        #In the data, every Alberta record had a -1(not reported) for contained percentage, so it is left out when empty
        contained_text = f"Contained: {fire['contained']:,.0f}%<br>" if fire["contained"] is not None else ""

        history_html = ""
        if fire["updates"] > 0:
            update_data = ""
            for update in reversed(fire["history"]):  #reverses it to get the newest updates first
                area = f"{update['hectares']:,.2f} ha" if update["hectares"] is not None else "n/a"
                update_data += f"{escape(update['status_date'])}: {escape(update['status'])}, {area}<br>"
            history_html = (  #Allows for scrolling down when out of space
                f"<hr><b>Earlier updates ({fire['updates']})</b>"
                f'<div style="max-height:120px; overflow-y:auto">{update_data}</div>'
            )

        popup_html = (  #Written so that if contained_text and history_html are not needed, they arent printed
            f"<b>{escape(str(fire['fire_id']))}</b><br>"
            f"Forest Region: {escape(fire['region'])}<br>"
            f"Status: {escape(fire['status'])}<br>"
            f"Area: {area_text}<br>"
            f"{contained_text}"
            f"Cause: {escape(str(fire['cause']))}<br>"
            f"Status Updated: {escape(str(fire['status_date']))}"
            f"{history_html}"
        )
        marker_colour = STATUS_COLOURS[fire["status"]]

        folium.CircleMarker(
            location=[fire["latitude"], fire["longitude"]],
            radius=7,
            color=marker_colour,
            fill=True,
            fill_color=marker_colour,
            fill_opacity=0.85,
            tooltip=fire["fire_id"],
            popup=folium.Popup(popup_html, max_width=232),
        ).add_to(wildfire_map)

    return wildfire_map


def show_fire_table(fires):
    """Show the map records below the map as a sortable and adjustable Streamlit table."""
    columns = ["fire_id", "region", "status", "hectares", "contained", "cause", "updates", "status_date"]
    table = pd.DataFrame(fires, columns=columns).rename(
        columns={
            "fire_id": "Fire ID",
            "region": "Forest Region",
            "status": "Status",
            "hectares": "Area (ha)",
            "contained": "Contained (%)",
            "cause": "Cause",
            "updates": "Updates",
            "status_date": "Status Date",
        }
    )
    if table["Contained (%)"].isna().all(): #This only becomes true if ALL values of contained are missing
        table = table.drop(columns="Contained (%)")
    #It is set at 2000 pixels because that is well wider than the total width of the page, and streamlit shrinks
    #it down to the maximum size automatically. This way all the data fit seamlessly and evenly
    st.dataframe(table, width=2000, hide_index=True)


def main():
    """Build the page: sidebar date selector, filter, and buttons. Load the data,
    use demo data if the live request fails, then show the metrics, map and table."""
    st.set_page_config(page_title="Project Wildfire", page_icon="🔥", layout="wide")
    st.markdown(  #This reduces the empty space above the title in streamlit, putting it as high as possible
        "<style>.block-container, [data-testid='stMainBlockContainer'] {padding-top: 1.36rem;}</style>",
        unsafe_allow_html=True,
    )

    st.title("🔥 Project Wildfire")
    st.caption("An Alberta wildfire monitoring dashboard using reported active-fire data from Canadian fire-management agencies.")

    st.sidebar.header("Map controls")

    selected_date = st.sidebar.date_input(
        "Fire snapshot date",
        value=date.today(),
        min_value=FIRST_AVAILABLE_DATE,
        max_value=date.today(),
        help="The active-fires service supports daily snapshots from August 16, 2010 onward.",
    )
    selected_statuses = st.sidebar.multiselect(
        "Show fire status",
        options=STATUS_LABELS,
        default=STATUS_LABELS,
    )
    use_demo_data = st.sidebar.checkbox("Use built-in demo data", value=False)
    refresh_requested = st.sidebar.button("Refresh live data")

    if refresh_requested:  #Uses a method that is part of the @st.cache_data decorator and clears the cache
        get_live_fires.clear()

    data_source = "Built-in demo data"  #default to demo data until otherwise changed
    source_note = "The demo records are invented for interface testing; they are not official historical fire records."

    if use_demo_data:
        raw_features = DEMO_FEATURES
    else:
        try:
            with st.spinner("Downloading wildfire data..."):
                raw_features = get_live_fires(selected_date)
            #%B %d, %Y formats it as "November 19, 2023" for example
            data_source = f"Shows fires whose reporting record was active at some point during {selected_date:%B %d, %Y}"
            source_note = "Data is cached for 15 minutes."
        except (requests.RequestException, ValueError) as error:  #For example if theres no internet
            raw_features = DEMO_FEATURES
            st.warning("The live wildfire service could not be reached, so the app is showing its built-in demo data.")
            source_note = f"Live-service error: {error}. Demo records are invented for interface testing."

    fires = clean_fire_data(raw_features)  #Gets the initial list of dictionaries of all the fires
    fires_by_id = group_fires(fires)  #Then gets the dictionary of lists of dictionaries of all the fires grouped by id
    latest_fires = get_latest_fires(fires_by_id)  #Then gets the list of dictionaries of all the most recent fires
    visible_fires = [fire for fire in latest_fires if fire["status"] in selected_statuses]  #Sidebar filter

    is_demo = data_source == "Built-in demo data"
    if is_demo:  #True when demo data is shown (by choice, or because the live request failed)
        st.subheader("Alberta active fires: demo data (invented records)")
    else:
        st.subheader(f"Alberta active fires — {selected_date:%B %d, %Y}")

    st.caption(f"{data_source}. {source_note}")
    show_metrics(visible_fires)

    if not visible_fires:
        st.info("No active Alberta fires on this date. Fire season runs roughly May to September, so try a summer date.")
    else:
        #returned_objects=[] stops map pans and clicks from rerunning the script
        st_folium(make_map(visible_fires), width=None, height=520, returned_objects=[])

    st.subheader("Displayed fire records")
    show_fire_table(visible_fires)

    with st.expander("About the data"):
        st.markdown(
            "**Source:** Canadian Wildland Fire Information System (CWFIS), Natural Resources Canada.\n\n"
            "It is for monitoring only, not emergency information. "
            "For safety updates use official Alberta Wildfire channels. \n\n"
            "**Status:** *Out of Control* = still spreading despite suppression; "
            "*Being Held* = expected to stay within planned boundaries; "
            "*Under Control* = no further spread expected.\n\n"
            "**Not shown:** Containment isn't reported for Alberta fires in this data. "
            "Region codes other than the ten forest areas appear as 'Other'."
        )


if __name__ == "__main__":
    main()
