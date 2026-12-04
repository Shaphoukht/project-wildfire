# Project Wildfire

An Alberta wildfire dashboard built with Python and Streamlit. It maps active fires for any date since the data begins, using live data from the Canadian Wildland Fire Information System (CWFIS).

%screenshot%

**Live demo:** 

## What it does

- Shows active Alberta fires on a map for a chosen date, coloured by status (Out of Control, Being Held, Under Control)
- Filters by fire status and shows summary numbers: fires displayed, total area, and how many are out of control
- Table with one row per fire, including how many earlier updates it had
- Click a dot to see its details and a scrollable list of earlier updates
- Shows the ten Alberta forest areas by name; any other region code appears as "Other (CODE)"
- Falls back to clearly labelled demo data if the live service can't be reached
- Caches data for 15 minutes, with a refresh button

## About the data

Source: CWFIS (Natural Resources Canada), through its WFS service. The app asks for Alberta records that were valid at some point during the chosen UTC day.

- A fire can have several records on the same day, one for each version. The app groups them by fire ID and shows the newest on the map.
- The source uses `-1` for "not reported", so those values are treated as missing. Containment is -1 for every Alberta record I checked, so it's hidden.
- Times are UTC.
- Reference: [How to access CWFIS data services](https://cwfis.cfs.nrcan.gc.ca/downloads/docs/en/how-tos/how-to-access-cwfis-data-services.pdf)

## Run it locally

```
pip install -r requirements.txt
streamlit run app.py
```

On Windows you can use `py -m pip install -r requirements.txt` and `py -m streamlit run app.py`. Developed with Python 3.14.

## Built with

Python, Streamlit, Folium (via streamlit-folium), pandas, requests

## How it was built

%%

## Limitations

%%