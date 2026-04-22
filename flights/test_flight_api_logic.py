import os
import django
import json

# Setup Django environment
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'agoda_be.settings')
django.setup()

from rest_framework.test import APIClient
from django.contrib.auth import get_user_model
User = get_user_model()
from airports.models import Airport
from airlines.models import Airline, Aircraft
from flights.models import Flight, FlightLeg, SeatClassPricing
from django.utils import timezone

def run_tests():
    client = APIClient()
    
    # 1. Login to get token
    user = User.objects.get(username="flight_customer")
    client.force_authenticate(user=user)
    
    # helper for data mapping
    sgn = Airport.objects.get(code="SGN")
    han = Airport.objects.get(code="HAN")
    va = Airline.objects.get(name="Vietnam Airlines")
    aircraft = Aircraft.objects.filter(airline=va).first()
    flight1 = Flight.objects.filter(airline=va).first()
    leg1 = flight1.legs.first() if flight1 else None
    seat_class1 = flight1.seat_classes.first() if flight1 else None
    
    results = []

    def log_result(objective, input_str, expected, actual_resp):
        status_code = actual_resp.status_code
        data = actual_resp.data if hasattr(actual_resp, 'data') else None
        is_success = data.get('isSuccess', False) if isinstance(data, dict) else False
        
        passed = (status_code in [200, 201])
        if "isSuccess=True" in expected and not is_success:
            passed = False
            
        result = "Pass" if passed else "Fail"
        note = ""
        if not passed:
            note = f"Status {status_code}. Data: {str(data)[:100]}"
        
        results.append({
            "objective": objective,
            "result": result,
            "note": note
        })
        print(f"{objective}: {result} {note}")

    tests = [
        ("Get flight list with default pagination", client.get("/api/flights/")),
        ("Get flight list with custom pagination", client.get("/api/flights/", {"current": 1, "pageSize": 5})),
        ("Handle invalid pageSize value", client.get("/api/flights/", {"pageSize": "abc"})),
        ("Filter by origin airport", client.get("/api/flights/", {"origin": sgn.id})),
        ("Filter by destination airport", client.get("/api/flights/", {"destination": han.id})),
        ("Filter by departure date", client.get("/api/flights/", {"departureDate": str(timezone.now().date() + django.utils.timezone.timedelta(days=1))})),
        ("Filter by departure hour (minimum)", client.get("/api/flights/", {"departureHour": 8})),
        ("Filter by arrival hour (minimum)", client.get("/api/flights/", {"arrivalHour": 10})),
        ("Filter by baggage included", client.get("/api/flights/", {"baggageIncluded": "true"})),
        ("Filter by multiple airlines", client.get("/api/flights/", {"airlines[]": [va.id]})),
        ("Filter by number of stops (Direct)", client.get("/api/flights/", {"stops[]": ["0"]})),
        ("Filter by number of stops (1 Stop)", client.get("/api/flights/", {"stops[]": ["1"]})),
        ("Filter by number of stops (>2)", client.get("/api/flights/", {"stops[]": [">2"]})),
        ("Filter by seat class", client.get("/api/flights/", {"seatClass": "economy"})),
        ("Filter by max duration", client.get("/api/flights/", {"maxDuration": 500})),
        ("Filter by max price", client.get("/api/flights/", {"maxPrice": 1000})),
        ("Sort by price ascending", client.get("/api/flights/", {"sortBy": "price_asc"})),
        ("Sort by price descending", client.get("/api/flights/", {"sortBy": "price_desc"})),
        ("Sort by duration ascending", client.get("/api/flights/", {"sortBy": "duration_asc"})),
        ("Sort by duration descending", client.get("/api/flights/", {"sortBy": "duration_desc"})),
        ("Get admin flight list", client.get("/api/flights/flights-for-admin/")),
        ("Admin: Filter by airline_id", client.get("/api/flights/flights-for-admin/", {"airline_id": va.id})),
        ("Admin: Filter by aircraft_id", client.get("/api/flights/flights-for-admin/", {"aircraft_id": aircraft.id if aircraft else 1})),
        ("Admin: Filter by min base price", client.get("/api/flights/flights-for-admin/", {"min_base_price": 50})),
        ("Admin: Filter by max base price", client.get("/api/flights/flights-for-admin/", {"max_base_price": 200})),
        ("Admin: Filter by baggage_included", client.get("/api/flights/flights-for-admin/", {"baggage_included": "True"})),
        ("Admin: Filter by min stops", client.get("/api/flights/flights-for-admin/", {"min_stops": 0})),
        ("Admin: Sort using custom format", client.get("/api/flights/flights-for-admin/", {"sort": "base_price-desc"})),
        ("Get flight detail", client.get(f"/api/flights/{flight1.id}/") if flight1 else None),
    ]

    # Add CRUD tests
    if flight1:
        tests.append(("Update flight (Partial)", client.patch(f"/api/flights/{flight1.id}/", {"base_price": 150}, format='json')))
        tests.append(("List flight legs", client.get("/api/flights/legs/")))
        tests.append(("Filter legs by flight_id", client.get("/api/flights/legs/", {"flight_id": flight1.id})))
        tests.append(("List seat class pricing", client.get("/api/flights/seat-classes/")))
        tests.append(("Filter pricing by flight_id", client.get("/api/flights/seat-classes/", {"flight_id": flight1.id})))
        tests.append(("List flight bookings", client.get("/api/flights/bookings/")))

    for obj, resp in tests:
        if resp:
            log_result(obj, "", "Success", resp)

    # Clean up flight (Delete test) - we do it last
    if flight1:
        # We don't actually want to delete seeded data for real if we want to re-run, 
        # but the user asked to test it. I'll test it on a newly created flight.
        new_f = client.post("/api/flights/", {"airline_id": va.id, "base_price": 100, "baggage_included": True}, format='json')
        if new_f.status_code == 201:
            nid = new_f.data['data']['id']
            log_result("Delete flight", f"DELETE /api/flights/{nid}/", "200 OK", client.delete(f"/api/flights/{nid}/"))

    return results

if __name__ == "__main__":
    results = run_tests()
    with open('test_results.json', 'w') as f:
        json.dump(results, f, indent=2)
