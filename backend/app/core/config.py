import os

NSE_ANNOUNCEMENTS_URL = "https://www.nseindia.com/api/corporate-announcements"
NSE_FILINGS_PAGE = "https://www.nseindia.com/companies-listing/corporate-filings-announcements"
BSE_ANNOUNCEMENTS_URL = "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w"
BSE_FILINGS_PAGE = "https://www.bseindia.com/corporates/ann.html"
REQUEST_INTERVAL_SECONDS = 1.0
INITIAL_LOOKBACK_DAYS = 120


def _poll_interval_from_environment() -> int:
    value = os.getenv("POLL_INTERVAL_SECONDS", "300")
    try:
        interval = int(value)
    except ValueError as error:
        raise RuntimeError("POLL_INTERVAL_SECONDS must be an integer") from error
    if interval < 60:
        raise RuntimeError("POLL_INTERVAL_SECONDS must be at least 60")
    return interval


POLL_INTERVAL_SECONDS = _poll_interval_from_environment()

COMPANIES = (
    {
        "symbol": "HDFCBANK",
        "name": "HDFC Bank Limited",
        "sector": "Banking",
        "bse_code": "500180",
    },
    {
        "symbol": "MARUTI",
        "name": "Maruti Suzuki India Limited",
        "sector": "Automobile",
        "bse_code": "532500",
    },
    {
        "symbol": "SUNPHARMA",
        "name": "Sun Pharmaceutical Industries Limited",
        "sector": "Pharmaceuticals",
        "bse_code": "524715",
    },
    {
        "symbol": "INFY",
        "name": "Infosys Limited",
        "sector": "Information Technology",
        "bse_code": "500209",
    },
    {
        "symbol": "RELIANCE",
        "name": "Reliance Industries Limited",
        "sector": "Energy and Conglomerate",
        "bse_code": "500325",
    },
    {
        "symbol": "HINDUNILVR",
        "name": "Hindustan Unilever Limited",
        "sector": "Consumer Goods",
        "bse_code": "500696",
    },
)
