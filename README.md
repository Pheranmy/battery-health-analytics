# Battery Ageing Analytics
Live dashboard: [https://battery-ageing-analytics.streamlit.app/]

This project looks at how three lithium-ion batteries changed over repeated charge and discharge cycles. I used Python and SQL to analyse the data, then built a Streamlit dashboard to make the results easier to explore.

The data is from NASA's Prognostics Center of Excellence battery dataset. The cells used are B0005, B0006 and B0007.

## What I looked at

The main focus was on:

- Changes in battery capacity and State of Health (SoH)
- How quickly each cell lost capacity
- Temperature and internal resistance as the cells aged
- Differences in charging behaviour
- When each cell crossed the health thresholds used in the analysis

This is an analysis of three laboratory-tested cells. It is not a battery failure prediction model.

## Tools used

- Python
- Pandas and NumPy
- SQLite and SQL
- SciPy
- Streamlit
- Matplotlib and Plotly

## Data

The dataset contains charge, discharge and impedance records for the three cells.

I originally tried to download the files from NASA, but the download link returned an access-denied error. I used a public copy of the three cell files from [Kaggle](https://www.kaggle.com/datasets/mefazurrahman/nasa-battery-dataset) instead. I have not independently checked that copy against NASA's original files.

A few details about the test setup are worth noting:

- All three cells were tested at an ambient temperature of 24 °C.
- Charging was carried out at about 1.5 A.
- The cells had different discharge cut-off voltages, so comparisons between them need to be treated with care.

The raw `.mat` files are not included in this repository.

## How the analysis was done

The MATLAB files were read with SciPy and the charge, discharge and impedance records were stored in a SQLite database.

For each cell, I calculated State of Health using the average capacity of its first three discharge cycles as the reference:

`SoH = (Discharge Capacity / Initial Reference Capacity) × 100`

I also calculated a five-cycle rolling average to make the general trend easier to see. The dashboard uses this smoothed value for its health status and threshold alerts.

To compare capacity fade, I used two measures:

- **Net loss:** the difference between the average SoH of the first three and last three cycles, adjusted for the number of cycles between them.
- **Fitted rate:** the slope of a straight-line fit through the SoH values.

The dashboard uses 85% as an early-warning threshold and 80% as a lower health threshold. These values can be changed in the dashboard. They are thresholds chosen for this analysis, not predictions of battery failure.

The summary calculations are defined in the SQL views and checked against calculations made separately in pandas.

## Results

### Capacity fade

| Cell | Initial capacity (Ah) | Final SoH | Net loss per 100 cycles | Fitted rate per 100 cycles |
| --- | ---: | ---: | ---: | ---: |
| B0005 | 1.846 | 71.8% | 17.69 | 20.95 |
| B0006 | 2.025 | 58.6% | 25.49 | 25.12 |
| B0007 | 1.884 | 76.0% | 14.99 | 17.35 |

B0006 had the highest capacity fade rate, while B0007 had the lowest. This only describes the three cells in this dataset. Their discharge cut-off voltages were different, so it would not be fair to use these results as a general ranking of battery quality.

The two fade-rate calculations are slightly different because capacity did not decline at a constant rate throughout the tests.

### Health threshold crossings

The following results use the five-cycle rolling average.

| Cell | First below 85% SoH | First below 80% SoH |
| --- | ---: | ---: |
| B0005 | Cycle 83 | Cycle 108 |
| B0006 | Cycle 55 | Cycle 63 |
| B0007 | Cycle 88 | Cycle 127 |

These crossings were identified after analysing the full dataset. They show how the selected thresholds relate to the observed capacity fade; they do not demonstrate predictive ability.

### Temperature

Average peak discharge temperature was higher in the worn health band (below 80% SoH) than in the healthy band (90% SoH and above).

| Cell | Healthy band | Worn band |
| --- | ---: | ---: |
| B0005 | 38.64 °C | 41.01 °C |
| B0006 | 38.14 °C | 40.78 °C |
| B0007 | 39.57 °C | 40.89 °C |

The increase was between 1.3 and 2.6 °C. The trend was not steady throughout the tests, and the data does not show that temperature caused the capacity loss.

### Internal resistance

Both electrolyte resistance (Re) and charge-transfer resistance (Rct) were higher in the worn health band for all three cells.

| Cell | Re: healthy to worn (Ω) | Rct: healthy to worn (Ω) |
| --- | ---: | ---: |
| B0005 | 0.0476 to 0.0587 | 0.0702 to 0.0828 |
| B0006 | 0.0619 to 0.0728 | 0.0816 to 0.0971 |
| B0007 | 0.0440 to 0.0627 | 0.0684 to 0.0879 |

This shows an association between lower SoH and higher resistance in these records. It does not establish a cause-and-effect relationship.

### Charging behaviour

A few things stood out from the charging data:

- The charging current was generally around 1.5 A.
- The time taken to reach full voltage decreased from the first third to the last third of the tests for all three cells.
- The amount of charge delivered also decreased over the same period.
- Peak charging temperature stayed around 29–30 °C on average, with no consistent trend across the cells.

Some charge records had unusual voltage or current values. I kept them in the database but excluded the records identified as implausible from the charging charts. The dashboard includes notes about these records.

## Dashboard

The Streamlit dashboard brings the results together. It includes:

- Battery health and threshold indicators
- SoH over time
- Capacity fade rates
- Temperature trends
- Internal resistance
- Charging behaviour

The warning and lower-health thresholds can be adjusted, and the dashboard displays findings calculated from the database.

## Running the project

The dashboard uses the SQLite database at `data/battery.db`.

To rebuild the database, download `B0005.mat`, `B0006.mat` and `B0007.mat` from the [NASA repository](https://www.nasa.gov/intelligent-systems-division/) or the [Kaggle dataset](https://www.kaggle.com/datasets/mefazurrahman/nasa-battery-dataset), and place them in `data/raw/`.

Install the required packages:

```bash
pip install -r requirements.txt
```

Run the scripts from the project folder:

```bash
python src/01_extract.py
python src/02_analyse.py
python src/03_run_sql.py
streamlit run app.py
```

To run selected SQL queries only, pass their query names. For example:

```bash
python src/03_run_sql.py Q7 Q8
```

## Project structure

```text
app.py                  Streamlit dashboard
src/01_extract.py       Reads the MATLAB files and builds the SQLite database
src/02_analyse.py       Runs the analysis and checks SQL results against pandas
src/03_run_sql.py       Runs the SQL queries
src/check_charge.py     Checks charge records
sql/views.sql           SQLite views used by the project
sql/queries.sql         SQL analysis queries
data/raw/               Source MATLAB files (download separately)
data/battery.db         SQLite database
figures/                Charts and other project figures
```

## Limitations

There are a few limitations to keep in mind:

- The analysis uses only three cells from one laboratory test programme.
- All three cells were tested at the same ambient temperature.
- The cells had different discharge cut-off voltages.
- The cells were cycled together, so they are not independent test samples.
- The dataset used is a public copy that I have not checked against NASA's original files.
- The health thresholds are fixed values applied to the data after the tests. No predictive model was developed.
- Temperature and resistance are compared with battery health, but the analysis does not establish that either one caused capacity loss.

## Data source

B. Saha and K. Goebel (2007). *Battery Data Set*. NASA Prognostics Data Repository, NASA Ames Research Center, Moffett Field, California.
