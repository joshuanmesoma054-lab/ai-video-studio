        if response.status_code != 200:
            raise HTTPException(
                response.status_code,
                f"Pixabay says: {response.text[:300]}"
            )
        return response.json().get("hits", [])
    except requests.RequestException as e:
        raise HTTPException(502, f"Connection error: {str(e)[:200]}")
