import requests

url = "https://techcrunch.com/wp-content/uploads/2025/04/GettyImages-2188124206.jpg"
headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0 Safari/537.36"
}

response = requests.get(url, headers=headers)
if response.status_code == 200:
    with open("openai_logo.png", "wb") as f:
        f.write(response.content)
    print("Image downloaded successfully")
else:
    print(f"Failed to download image: {response.status_code}")
