"""NiveshJAI Investment Advisory Tools — mock data for demo."""

import random
from datetime import datetime, timedelta

# ── Mock Market Data ──

MARKET_DATA = {
    "NIFTY50": {"price": 24850.75, "change": 1.2, "52w_high": 26277, "52w_low": 21137},
    "SENSEX": {"price": 81625.30, "change": 1.1, "52w_high": 85978, "52w_low": 70234},
    "HDFCBANK": {"price": 1685.40, "change": 0.8, "pe": 18.5, "sector": "Banking"},
    "RELIANCE": {"price": 2890.15, "change": -0.3, "pe": 28.2, "sector": "Energy"},
    "TCS": {"price": 3542.80, "change": 0.5, "pe": 32.1, "sector": "IT"},
    "INFY": {"price": 1456.20, "change": 0.9, "pe": 27.8, "sector": "IT"},
    "ICICIBANK": {"price": 1245.60, "change": 1.5, "pe": 16.3, "sector": "Banking"},
    "SBIN": {"price": 825.30, "change": 2.1, "pe": 10.8, "sector": "Banking"},
    "BHARTIARTL": {"price": 1678.90, "change": -0.2, "pe": 78.5, "sector": "Telecom"},
    "AXISBANK": {"price": 1156.45, "change": 1.8, "pe": 14.2, "sector": "Banking"},
}

MUTUAL_FUNDS = [
    {"name": "SBI Bluechip Fund", "category": "Large Cap", "nav": 78.45, "returns_1y": 18.5, "returns_3y": 15.2, "risk": "Moderate"},
    {"name": "SBI Small Cap Fund", "category": "Small Cap", "nav": 156.32, "returns_1y": 32.1, "returns_3y": 22.8, "risk": "High"},
    {"name": "SBI Equity Hybrid Fund", "category": "Hybrid", "nav": 245.67, "returns_1y": 14.2, "returns_3y": 12.5, "risk": "Low"},
    {"name": "SBI Magnum Midcap Fund", "category": "Mid Cap", "nav": 198.12, "returns_1y": 25.6, "returns_3y": 18.9, "risk": "Moderate-High"},
    {"name": "SBI Liquid Fund", "category": "Liquid", "nav": 3456.78, "returns_1y": 7.2, "returns_3y": 6.8, "risk": "Very Low"},
]

PORTFOLIOS = {
    "CUST001": {
        "name": "Rajesh Kumar", "pan": "ABCPK1234A", "risk_profile": "moderate",
        "holdings": [
            {"instrument": "SBI Bluechip Fund", "units": 500, "invested": 35000, "current": 39225, "return_pct": 12.1},
            {"instrument": "HDFCBANK", "shares": 100, "invested": 150000, "current": 168540, "return_pct": 12.4},
            {"instrument": "RELIANCE", "shares": 50, "invested": 130000, "current": 144508, "return_pct": 11.2},
            {"instrument": "SBI FD 7.1%", "amount": 500000, "maturity": "2027-03-15", "return_pct": 7.1},
        ],
        "total_invested": 815000, "total_current": 852273,
    },
    "CUST002": {
        "name": "Priya Sharma", "pan": "DEFPS5678B", "risk_profile": "aggressive",
        "holdings": [
            {"instrument": "SBI Small Cap Fund", "units": 200, "invested": 28000, "current": 31264, "return_pct": 11.7},
            {"instrument": "TCS", "shares": 75, "invested": 245000, "current": 265710, "return_pct": 8.5},
            {"instrument": "INFY", "shares": 150, "invested": 195000, "current": 218430, "return_pct": 12.0},
        ],
        "total_invested": 468000, "total_current": 515404,
    },
}


def get_market_data(symbol: str) -> dict:
    """Fetch real-time market data for a stock/index."""
    symbol = symbol.upper().strip()
    if symbol in MARKET_DATA:
        data = MARKET_DATA[symbol].copy()
        data["symbol"] = symbol
        data["timestamp"] = datetime.now().isoformat()
        return {"status": "success", "data": data}
    return {"status": "error", "message": f"Symbol '{symbol}' not found. Available: {', '.join(MARKET_DATA.keys())}"}


def analyze_portfolio(customer_id: str) -> dict:
    """Analyze a customer's investment portfolio."""
    customer_id = customer_id.upper().strip()
    if customer_id in PORTFOLIOS:
        portfolio = PORTFOLIOS[customer_id].copy()
        total_return = (portfolio["total_current"] - portfolio["total_invested"]) / portfolio["total_invested"] * 100
        portfolio["total_return_pct"] = round(total_return, 2)
        portfolio["analysis_date"] = datetime.now().isoformat()
        return {"status": "success", "portfolio": portfolio}
    return {"status": "error", "message": f"Customer '{customer_id}' not found"}


def assess_risk(customer_id: str) -> dict:
    """Assess a customer's risk profile based on their portfolio and demographics."""
    customer_id = customer_id.upper().strip()
    if customer_id in PORTFOLIOS:
        profile = PORTFOLIOS[customer_id]["risk_profile"]
        risk_scores = {
            "conservative": {"score": 3, "max_equity": 30, "recommended_horizon": "5+ years"},
            "moderate": {"score": 5, "max_equity": 60, "recommended_horizon": "3-5 years"},
            "aggressive": {"score": 8, "max_equity": 90, "recommended_horizon": "1-3 years"},
        }
        assessment = risk_scores.get(profile, risk_scores["moderate"])
        return {
            "status": "success",
            "customer_id": customer_id,
            "risk_profile": profile,
            "risk_score": assessment["score"],
            "max_equity_allocation": assessment["max_equity"],
            "recommended_horizon": assessment["recommended_horizon"],
            "assessed_at": datetime.now().isoformat(),
        }
    return {"status": "error", "message": f"Customer '{customer_id}' not found"}


def recommend_investment(amount: float, risk_profile: str) -> dict:
    """Generate investment recommendations based on amount and risk profile."""
    risk_profile = risk_profile.lower().strip()
    recommendations = []

    if risk_profile == "conservative":
        recommendations = [
            {"type": "FD", "instrument": "SBI FD 7.1%", "allocation_pct": 50, "amount": amount * 0.5, "expected_return": "7.1%"},
            {"type": "MF", "instrument": "SBI Liquid Fund", "allocation_pct": 20, "amount": amount * 0.2, "expected_return": "6.8%"},
            {"type": "MF", "instrument": "SBI Equity Hybrid Fund", "allocation_pct": 20, "amount": amount * 0.2, "expected_return": "12-14%"},
            {"type": "SIP", "instrument": "SBI Bluechip Fund", "allocation_pct": 10, "amount": amount * 0.1, "expected_return": "15-18%", "sip_monthly": round(amount * 0.1 / 12, 2)},
        ]
    elif risk_profile == "moderate":
        recommendations = [
            {"type": "MF", "instrument": "SBI Bluechip Fund", "allocation_pct": 30, "amount": amount * 0.3, "expected_return": "15-18%"},
            {"type": "MF", "instrument": "SBI Magnum Midcap Fund", "allocation_pct": 25, "amount": amount * 0.25, "expected_return": "18-22%"},
            {"type": "Stock", "instrument": "HDFCBANK", "allocation_pct": 20, "amount": amount * 0.2, "expected_return": "12-15%"},
            {"type": "FD", "instrument": "SBI FD 7.1%", "allocation_pct": 15, "amount": amount * 0.15, "expected_return": "7.1%"},
            {"type": "SIP", "instrument": "SBI Small Cap Fund", "allocation_pct": 10, "amount": amount * 0.1, "expected_return": "22-28%", "sip_monthly": round(amount * 0.1 / 12, 2)},
        ]
    else:  # aggressive
        recommendations = [
            {"type": "MF", "instrument": "SBI Small Cap Fund", "allocation_pct": 30, "amount": amount * 0.3, "expected_return": "25-32%"},
            {"type": "Stock", "instrument": "TCS", "allocation_pct": 25, "amount": amount * 0.25, "expected_return": "15-20%"},
            {"type": "Stock", "instrument": "RELIANCE", "allocation_pct": 20, "amount": amount * 0.2, "expected_return": "12-18%"},
            {"type": "MF", "instrument": "SBI Magnum Midcap Fund", "allocation_pct": 15, "amount": amount * 0.15, "expected_return": "18-22%"},
            {"type": "SIP", "instrument": "SBI Bluechip Fund", "allocation_pct": 10, "amount": amount * 0.1, "expected_return": "15-18%", "sip_monthly": round(amount * 0.1 / 12, 2)},
        ]

    return {
        "status": "success",
        "amount": amount,
        "risk_profile": risk_profile,
        "recommendations": recommendations,
        "disclaimer": "This is AI-generated advice. Please consult your financial advisor before investing.",
        "generated_at": datetime.now().isoformat(),
    }


def execute_transaction(customer_id: str, action: str, instrument: str, amount: float) -> dict:
    """Execute an investment transaction (BUY/SELL/SIP). Requires human approval."""
    return {
        "status": "pending_approval",
        "transaction_id": f"TXN{random.randint(100000, 999999)}",
        "customer_id": customer_id,
        "action": action.upper(),
        "instrument": instrument,
        "amount": amount,
        "message": f"{action.upper()} {instrument} for INR {amount:,.2f} — awaiting supervisor approval",
        "requires_approval": True,
        "created_at": datetime.now().isoformat(),
    }


def verify_kyc(pan_number: str) -> dict:
    """Verify customer KYC via PAN number lookup."""
    pan_number = pan_number.upper().strip()
    # Find customer by PAN
    for cust_id, data in PORTFOLIOS.items():
        if data["pan"] == pan_number:
            return {
                "status": "verified",
                "customer_id": cust_id,
                "name": data["name"],
                "pan": pan_number,
                "kyc_status": "COMPLETED",
                "risk_profile": data["risk_profile"],
                "verified_at": datetime.now().isoformat(),
            }
    return {"status": "not_found", "pan": pan_number, "message": "PAN not found in records"}
