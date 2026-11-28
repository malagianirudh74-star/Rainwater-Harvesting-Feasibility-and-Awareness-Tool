# ============================================================
# 1. IMPORT REQUIRED LIBRARIES
# ============================================================

from flask import Flask, render_template, request, session, redirect, url_for

import requests
import math
import os


# ============================================================
# 2. CREATE THE FLASK APPLICATION
# ============================================================

app = Flask(__name__)

# Secret key is required for Flask sessions.
app.secret_key = os.environ.get(
    "FLASK_SECRET_KEY",
    "development-secret-key-change-before-deployment"
)

# Session cookie configuration.
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"


# ============================================================
# 3. DEFINE PROJECT CONSTANTS
# ============================================================

# Historical rainfall period.
START_DATE = "2016-01-01"
END_DATE = "2025-12-31"

NUMBER_OF_YEARS = 10

# Number of calendar days from 2016 to 2025.
EXPECTED_DAYS = 3653

# Runoff coefficients for different roof materials.
RUNOFF_COEFFICIENTS = {
    "concrete": 0.70,
    "metal": 0.90,
    "tiled": 0.75
}


# ============================================================
# 4. HOME PAGE
# ============================================================

@app.route("/")
def home():

    return render_template("index.html")


# ============================================================
# 5. LOCATION-ENTRY PAGE
# ============================================================

@app.route("/calculator")
def calculator():

    # Clear previous calculation information.
    session.pop("city", None)
    session.pop("state", None)
    session.pop("rainfall", None)
    session.pop("calculation", None)

    return render_template("location.html")


# ============================================================
# 6. FETCH LOCATION AND ANNUAL RAINFALL
# ============================================================

@app.route("/get_rainfall", methods=["POST"])
def get_rainfall():

    city = request.form.get("city", "").strip()

    if not city:
        return "Please enter a city name.", 400

    geocoding_url = "https://geocoding-api.open-meteo.com/v1/search"

    # ----------------------------------------------------
    # STEP 1: HANDLE KNOWN CITY NAME VARIATIONS
    # ----------------------------------------------------

    # Hubli and Hubballi refer to the same city.
    # Adding Karnataka prevents an incorrect state match.
    city_aliases = {
        "hubli": "Hubballi, Karnataka",
        "hubballi": "Hubballi, Karnataka"
    }

    search_name = city_aliases.get(city.lower(), city)

    params = {
        "name": search_name,
        "count": 10,
        "language": "en",
        "format": "json",
        "countryCode": "IN"
    }

    try:

        # ----------------------------------------------------
        # STEP 2: FETCH LOCATION DETAILS
        # ----------------------------------------------------

        response = requests.get(
            geocoding_url,
            params=params,
            timeout=15
        )

        response.raise_for_status()

        data = response.json()

        if not isinstance(data, dict) or not data.get("results"):
            return "Location not found. Please enter a valid Indian city.", 404

        results = data["results"]

        # For Hubli/Hubballi, accept only Karnataka results.
        if city.lower() in ["hubli", "hubballi"]:

            matching_locations = [
                location for location in results
                if location.get("admin1", "").strip().lower() == "karnataka"
            ]

            if not matching_locations:
                return "Could not verify Hubballi in Karnataka. Please try again.", 404

            location = matching_locations[0]

        else:

            # Prefer an exact city-name match instead of blindly
            # accepting the first result.
            exact_matches = [
                location for location in results
                if location.get("name", "").strip().lower() == city.lower()
            ]

            if exact_matches:
                location = exact_matches[0]
            else:
                location = results[0]

        city_name = location["name"]
        state_name = location.get("admin1", "Not available")

        # Confirm that the selected location belongs to India.
        if location.get("country_code", "").upper() != "IN":
            return "The selected location is not in India.", 400

        latitude = float(location["latitude"])
        longitude = float(location["longitude"])

        if not math.isfinite(latitude) or not math.isfinite(longitude):
            return "Invalid geographical coordinates received.", 502

        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            return "Invalid geographical coordinates received.", 502

        # ----------------------------------------------------
        # STEP 3: FETCH HISTORICAL RAINFALL DATA
        # ----------------------------------------------------

        weather_url = "https://archive-api.open-meteo.com/v1/archive"

        weather_params = {
            "latitude": latitude,
            "longitude": longitude,
            "start_date": START_DATE,
            "end_date": END_DATE,
            "daily": "precipitation_sum",
            "timezone": "auto",
            "models": "era5"
        }

        weather_response = requests.get(
            weather_url,
            params=weather_params,
            timeout=30
        )

        weather_response.raise_for_status()

        weather_data = weather_response.json()

        # ----------------------------------------------------
        # STEP 4: EXTRACT DAILY RAINFALL VALUES
        # ----------------------------------------------------

        if not isinstance(weather_data, dict) or "daily" not in weather_data:
            return "Historical rainfall data is unavailable.", 502

        daily_data = weather_data["daily"]

        dates = daily_data.get("time", [])
        daily_rainfall = daily_data.get("precipitation_sum", [])

        if len(dates) != EXPECTED_DAYS or len(daily_rainfall) != EXPECTED_DAYS:
            return "Incomplete historical rainfall data received. Please try again.", 502

        if dates[0] != START_DATE or dates[-1] != END_DATE:
            return "Historical rainfall data does not cover the required period.", 502

        # ----------------------------------------------------
        # STEP 5: VALIDATE RAINFALL RECORDS
        # ----------------------------------------------------

        valid_rainfall = []

        for value in daily_rainfall:

            if value is None:
                return "Some rainfall records are missing. Please try again.", 502

            value = float(value)

            if not math.isfinite(value) or value < 0:
                return "Invalid rainfall information received from the API.", 502

            valid_rainfall.append(value)

        # ----------------------------------------------------
        # STEP 6: CALCULATE AVERAGE ANNUAL RAINFALL
        # ----------------------------------------------------

        total_rainfall = sum(valid_rainfall)

        annual_rainfall = total_rainfall / NUMBER_OF_YEARS

        if not math.isfinite(annual_rainfall):
            return "Unable to calculate average annual rainfall.", 502

        # Display selected location and rainfall information.
        print("Selected location:", city_name)
        print("Selected state:", state_name)
        print("Latitude:", latitude)
        print("Longitude:", longitude)
        print("Valid rainfall records:", len(valid_rainfall))
        print("Total rainfall:", total_rainfall)
        print("Average annual rainfall:", annual_rainfall)

        # ----------------------------------------------------
        # STEP 7: STORE INFORMATION IN SESSION
        # ----------------------------------------------------

        session["city"] = city_name
        session["state"] = state_name
        session["rainfall"] = annual_rainfall

        # ----------------------------------------------------
        # STEP 8: DISPLAY CALCULATOR PAGE
        # ----------------------------------------------------

        return render_template(
            "calculator.html",
            rainfall=annual_rainfall,
            city=city_name,
            state=state_name
        )

    except requests.exceptions.RequestException:

        return "Unable to connect to the weather service. Please try again.", 503

    except (ValueError, KeyError, TypeError, IndexError):

        return "Unable to process the rainfall information. Please try again.", 502


# ============================================================
# 7. CALCULATE RAINWATER COLLECTION POTENTIAL
# ============================================================

@app.route("/calculate", methods=["POST"])
def calculate():

    try:

        # ----------------------------------------------------
        # STEP 1: RECEIVE USER INPUT
        # ----------------------------------------------------

        roof_area_input = request.form.get("roof_area", "").strip()

        roof_type = request.form.get("roof_type", "").strip()

        if not roof_area_input:
            raise ValueError("Please enter the roof area.")

        roof_area = float(roof_area_input)

        # ----------------------------------------------------
        # STEP 2: VALIDATE ROOF AREA
        # ----------------------------------------------------

        if not math.isfinite(roof_area) or roof_area <= 0:
            raise ValueError("Roof area must be greater than zero.")

        # ----------------------------------------------------
        # STEP 3: RETRIEVE LOCATION AND RAINFALL
        # ----------------------------------------------------

        city = session.get("city")
        state = session.get("state")
        rainfall = session.get("rainfall")

        if city is None or rainfall is None:

            return redirect(url_for("calculator"))

        rainfall = float(rainfall)

        if not math.isfinite(rainfall) or rainfall < 0:
            raise ValueError("Invalid annual rainfall information.")

        # ----------------------------------------------------
        # STEP 4: VALIDATE ROOF MATERIAL
        # ----------------------------------------------------

        if roof_type not in RUNOFF_COEFFICIENTS:
            raise ValueError("Please select a valid roof material.")

        runoff_coefficient = RUNOFF_COEFFICIENTS[roof_type]

        # ----------------------------------------------------
        # STEP 5: CALCULATE RAINWATER POTENTIAL
        # ----------------------------------------------------

        # Formula:
        # Potential = Roof Area x Annual Rainfall x Runoff Coefficient
        #
        # 1 mm rainfall over 1 square metre = 1 litre.

        potential = roof_area * rainfall * runoff_coefficient

        if not math.isfinite(potential):
            raise ValueError("Unable to calculate rainwater potential.")

        # ----------------------------------------------------
        # STEP 6: STORE CALCULATION INFORMATION
        # ----------------------------------------------------

        calculation = {
            "city": city,
            "state": state,
            "rainfall": rainfall,
            "roof_area": roof_area,
            "roof_type": roof_type,
            "runoff_coefficient": runoff_coefficient,
            "potential": potential
        }

        # Store the calculation for the feasibility component.
        session["calculation"] = calculation

        # ----------------------------------------------------
        # STEP 7: DISPLAY RESULT
        # ----------------------------------------------------

        return render_template(
            "result.html",
            potential=potential,
            roof_area=roof_area,
            rainfall=rainfall,
            roof_type=roof_type,
            runoff_coefficient=runoff_coefficient,
            city=city
        )

    except (ValueError, KeyError, TypeError, OverflowError):

        return render_template(
            "calculator.html",
            error="Invalid input. Please check your entries and try again.",
            city=session.get("city", ""),
            rainfall=session.get("rainfall", ""),
            roof_area=request.form.get("roof_area", "")
        )


# ============================================================
# 8. DISPLAY FEASIBILITY
# ============================================================

@app.route("/feasibility")
def feasibility():

    # Retrieve the previous rainwater calculation.
    calculation = session.get("calculation")

    # Feasibility requires a completed potential calculation.
    if calculation is None:

        return render_template(
            "feasibility.html",
            calculation=None
        )

    # Display the feasibility page.
    return render_template(
        "feasibility.html",
        calculation=calculation,
        result=None
    )


# ============================================================
# 9. ASSESS FEASIBILITY
# ============================================================

@app.route("/assess_feasibility", methods=["POST"])
def assess_feasibility():

    # Retrieve the saved calculation.
    calculation = session.get("calculation")

    if calculation is None:

        return redirect(url_for("feasibility"))

    try:

        # ----------------------------------------------------
        # STEP 1: RECEIVE DAILY WATER REQUIREMENT
        # ----------------------------------------------------

        demand_input = request.form.get("daily_demand", "").strip()

        if not demand_input:
            raise ValueError("Please enter the daily water requirement.")

        daily_demand = float(demand_input)

        # Validate the entered water requirement.
        if not math.isfinite(daily_demand) or daily_demand <= 0:
            raise ValueError("Daily water requirement must be greater than zero.")

        # ----------------------------------------------------
        # STEP 2: CALCULATE DAILY RAINWATER POTENTIAL
        # ----------------------------------------------------

        annual_potential = float(calculation["potential"])

        daily_potential = annual_potential / 365

        # ----------------------------------------------------
        # STEP 3: CALCULATE ANNUAL WATER REQUIREMENT
        # ----------------------------------------------------

        annual_demand = daily_demand * 365

        # ----------------------------------------------------
        # STEP 4: CALCULATE POTENTIAL DEMAND COVERAGE
        # ----------------------------------------------------

        coverage = (annual_potential / annual_demand) * 100

        # ----------------------------------------------------
        # STEP 5: PREPARE FEASIBILITY OBSERVATION
        # ----------------------------------------------------

        if coverage < 100:

            assessment = (
                "The estimated annual rainwater collection potential "
                "is lower than the entered annual water requirement."
            )

            recommendation = (
                "Rainwater harvesting may be considered as a supplementary "
                "water source. Additional water sources may be required."
            )

        elif coverage == 100:

            assessment = (
                "The estimated annual rainwater collection potential "
                "equals the entered annual water requirement."
            )

            recommendation = (
                "The annual quantities are equal in theory. Appropriate "
                "storage and careful water management are necessary."
            )

        else:

            assessment = (
                "The estimated annual rainwater collection potential "
                "exceeds the entered annual water requirement."
            )

            recommendation = (
                "The estimated annual quantity is sufficient to meet "
                "the entered annual requirement in theory. Proper storage "
                "and seasonal water management are still necessary."
            )

        # ----------------------------------------------------
        # STEP 6: STORE ASSESSMENT RESULTS
        # ----------------------------------------------------

        result = {
            "daily_demand": daily_demand,
            "annual_demand": annual_demand,
            "daily_potential": daily_potential,
            "annual_potential": annual_potential,
            "coverage": coverage,
            "assessment": assessment,
            "recommendation": recommendation
        }

        # ----------------------------------------------------
        # STEP 7: DISPLAY FEASIBILITY RESULT
        # ----------------------------------------------------

        return render_template(
            "feasibility.html",
            calculation=calculation,
            result=result
        )

    except (ValueError, TypeError, KeyError, OverflowError):

        return render_template(
            "feasibility.html",
            calculation=calculation,
            result=None,
            error="Please enter a valid positive daily water requirement."
        )


# ============================================================
# 10. STORAGE TANK CAPACITY CALCULATOR
# ============================================================

@app.route("/storage_tank")
def storage_tank():

    # Retrieve the previous rainwater calculation, if available.
    calculation = session.get("calculation")

    return render_template(
        "storage_tank.html",
        calculation=calculation,
        result=None
    )


@app.route("/calculate_storage_tank", methods=["POST"])
def calculate_storage_tank():

    # Retrieve the previous rainwater calculation.
    calculation = session.get("calculation")

    try:

        # ----------------------------------------------------
        # STEP 1: RECEIVE USER INPUT
        # ----------------------------------------------------

        daily_demand_input = request.form.get("daily_demand", "").strip()

        storage_days_input = request.form.get("storage_days", "").strip()

        if not daily_demand_input or not storage_days_input:
            raise ValueError("Please enter both required values.")

        daily_demand = float(daily_demand_input)

        storage_days = int(storage_days_input)

        # ----------------------------------------------------
        # STEP 2: VALIDATE USER INPUT
        # ----------------------------------------------------

        if not math.isfinite(daily_demand) or daily_demand <= 0:
            raise ValueError("Daily water requirement must be greater than zero.")

        if storage_days <= 0 or storage_days > 365:
            raise ValueError("Storage days must be between 1 and 365.")

        # ----------------------------------------------------
        # STEP 3: CALCULATE REQUIRED TANK CAPACITY
        # ----------------------------------------------------

        # Formula:
        # Tank Capacity = Daily Water Requirement x Storage Days

        tank_capacity = daily_demand * storage_days

        if not math.isfinite(tank_capacity) or tank_capacity <= 0:
            raise ValueError("Unable to calculate tank capacity.")

        # Convert litres into kilolitres.
        tank_capacity_kl = tank_capacity / 1000

        # ----------------------------------------------------
        # STEP 4: RETRIEVE ANNUAL RAINWATER POTENTIAL
        # ----------------------------------------------------

        annual_potential = None

        if calculation is not None:

            annual_potential = float(calculation.get("potential", 0))

            if not math.isfinite(annual_potential) or annual_potential < 0:
                annual_potential = None

        # ----------------------------------------------------
        # STEP 5: PREPARE STORAGE TANK RESULT
        # ----------------------------------------------------

        result = {
            "daily_demand": daily_demand,
            "storage_days": storage_days,
            "tank_capacity": tank_capacity,
            "tank_capacity_kl": tank_capacity_kl,
            "annual_potential": annual_potential
        }

        # ----------------------------------------------------
        # STEP 6: DISPLAY STORAGE TANK RESULT
        # ----------------------------------------------------

        return render_template(
            "storage_tank.html",
            calculation=calculation,
            result=result
        )

    except (ValueError, TypeError, OverflowError):

        return render_template(
            "storage_tank.html",
            calculation=calculation,
            result=None,
            error="Please enter a valid daily water requirement and storage period."
        )


# ============================================================
# 11. AWARENESS MODULE
# ============================================================

@app.route("/awareness")
def awareness():

    return render_template("awareness.html")


# ============================================================
# 12. RUN THE FLASK APPLICATION
# ============================================================

if __name__ == "__main__":

    # Debug mode is enabled for local development.
    # Disable it before public deployment.
    app.run(debug=True)