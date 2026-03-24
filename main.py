import os
import json
import anthropic
from fastapi import FastAPI, Request, Form, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import uvicorn
from typing import Optional

app = FastAPI()

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

def load_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default if default is not None else []

@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    customers = load_json("data/customers.json", [])
    return templates.TemplateResponse("index.html", {
        "request": request,
        "customers": customers
    })

@app.post("/generate-proposal")
async def generate_proposal(
    customer_name: str = Form(...),
    address: str = Form(...),
    monthly_usage: float = Form(...),
    roof_size: float = Form(...),
    roof_direction: str = Form(...),
    shading: str = Form(...),
    budget: Optional[float] = Form(None)
):
    if not customer_name.strip() or not address.strip():
        raise HTTPException(status_code=400, detail="Customer name and address are required")
    
    # Load equipment data for context
    equipment = load_json("data/equipment.json", [])
    utility_rates = load_json("data/utility_rates.json", [])
    
    # Calculate basic system sizing
    annual_usage = monthly_usage * 12
    # Assuming 5 peak sun hours and 80% system efficiency
    system_size_kw = annual_usage / (5 * 365 * 0.8)
    
    # Prepare context for Claude
    context = f"""
    Customer: {customer_name}
    Address: {address}
    Monthly electricity usage: {monthly_usage} kWh
    Annual usage: {annual_usage} kWh
    Roof size: {roof_size} sq ft
    Roof direction: {roof_direction}
    Shading conditions: {shading}
    Calculated system size needed: {system_size_kw:.1f} kW
    Budget constraint: ${budget:,}" if budget else "Not specified"
    """
    
    try:
        client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
        
        message = client.messages.create(
            model=os.environ.get("ANTHROPIC_MODEL", "claude-3-haiku-20240307"),
            max_tokens=2500,
            system="""You are a solar energy consultant creating professional proposals. Analyze customer utility usage, roof specifications, and requirements to generate comprehensive solar proposals with system sizing, equipment recommendations, financial analysis including payback periods, installation timeline, and financing options.

Structure your response as a professional proposal document with:
1. Executive Summary
2. Recommended System Specifications
3. Financial Analysis (costs, savings, payback period)
4. Installation Timeline
5. Equipment Details
6. Financing Options
7. Next Steps

Use industry-standard calculations and realistic pricing. Be specific with numbers and recommendations.""",
            messages=[{
                "role": "user",
                "content": f"Generate a comprehensive solar proposal for this customer:\n\n{context}"
            }]
        )
        
        proposal_content = message.content[0].text
        
        return {
            "success": True,
            "proposal": proposal_content,
            "customer_name": customer_name,
            "system_size": f"{system_size_kw:.1f} kW",
            "estimated_savings": f"${annual_usage * 0.12 * 0.8:,.0f}/year"
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to generate proposal: {str(e)}")

@app.get("/customers")
async def get_customers():
    customers = load_json("data/customers.json", [])
    return {"customers": customers}

@app.get("/api/customers/{customer_id}")
async def get_customer(customer_id: str):
    customers = load_json("data/customers.json", [])
    customer = next((c for c in customers if c["id"] == customer_id), None)
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    return customer

@app.post("/prefill-permit")
async def prefill_permit(
    customer_id: str = Form(...),
    jurisdiction: str = Form(...),
    system_size: float = Form(...)
):
    # Get customer data
    customers = load_json("data/customers.json", [])
    customer = next((c for c in customers if c["id"] == customer_id), None)
    if not customer:
        raise HTTPException(status_code=400, detail="Customer not found")
    
    # Get permit requirements
    permits = load_json("data/permits.json", [])
    permit_info = next((p for p in permits if p["jurisdiction"].lower() == jurisdiction.lower()), None)
    if not permit_info:
        raise HTTPException(status_code=400, detail="Jurisdiction not found")
    
    context = f"""
    Customer: {customer["name"]}
    Address: {customer["address"]}
    System Size: {system_size} kW
    Jurisdiction: {jurisdiction}
    Required Forms: {', '.join(permit_info.get('required_forms', []))}
    Permit Requirements: {permit_info.get('requirements', [])}
    """
    
    try:
        client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
        
        message = client.messages.create(
            model=os.environ.get("ANTHROPIC_MODEL", "claude-3-haiku-20240307"),
            max_tokens=1500,
            system="You are a permit specialist for solar installations. Pre-fill permit applications with accurate technical and customer information. Provide structured form data that can be directly entered into municipal permit systems.",
            messages=[{
                "role": "user",
                "content": f"Pre-fill the permit application for this solar installation:\n\n{context}"
            }]
        )
        
        return {
            "success": True,
            "prefilled_data": message.content[0].text,
            "jurisdiction": jurisdiction,
            "estimated_fee": permit_info.get("base_fee", 0) + (system_size * permit_info.get("per_kw_fee", 0))
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to prefill permit: {str(e)}")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)