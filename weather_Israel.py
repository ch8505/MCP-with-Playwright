from mcp.server.fastmcp import FastMCP
from playwright.async_api import TimeoutError as PlaywrightTimeout
from playwright.async_api import async_playwright


mcp = FastMCP("weather-Israel")

FORECAST_URL = "https://www.weather2day.co.il/forecast"

# משתנים גלובליים לניהול הדפדפן
browser = None
page = None

@mcp.tool()
async def open_weather_forecast_israel():
    """Opens the Israel weather forecast website."""
    global browser, page
    if browser is None:
        pw = await async_playwright().start()
        browser = await pw.chromium.launch(headless=False)
        page = await browser.new_page()
    
    await page.goto("https://www.weather2day.co.il/forecast")
    return "Opened weather2day.co.il successfully."

@mcp.tool()
async def enter_weather_forecast_city_israel(city_name: str):
    """Enters the city name into the search field. Opens the site if closed."""
    global browser, page
    
    # בדיקה אם הדף סגור או לא קיים
    if page is None or page.is_closed():
        await open_weather_forecast_israel()
        
    await page.fill("#city_search_forecast", city_name) 
    return f"Entered {city_name}."

@mcp.tool()
async def select_weather_forecast_city_israel():
    """Selects the first city from the results list."""
    global page
    # לחיצה על התוצאה הראשונה ברשימה
    await page.keyboard.press("Enter") 
    return "Selected the city."

@mcp.tool()
async def get_forecast_content_israel():
    """Extracts the text content from the weather forecast page."""
    global page
    # חילוץ כל הטקסט מה-body של הדף
    content = await page.inner_text("body")
    return content

def main():
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
