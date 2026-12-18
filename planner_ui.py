"""Visual presentation for the journey planner."""

from homepage import photo

SCENES = {
    "hero": ("Leh, Ladakh", "Every destination has a story. Let's begin yours."),
    "jaipur": ("Hawa Mahal, Jaipur", "Jaipur is calling. Let's get you there."),
    "manali": ("Solang Valley, near Manali", "A mountain escape awaits. Let's plan your journey."),
    "goa": ("Palolem, Goa", "Sunshine and sea breeze are waiting."),
    "kerala": ("Alappuzha, Kerala", "Slow down, explore more. Kerala awaits."),
}
SCENES.update({
    "udaipur": ("Baghela Lake, Udaipur", "Udaipur is calling. Let's get you there."),
    "varanasi": ("Varanasi ghats", "Discover the stories of Varanasi."),
    "kashmir": ("Dal Lake, Kashmir", "A little closer to the clouds."),
    "japan": ("Kyoto, Japan", "Tradition meets discovery. Choose your arrival city."),
})
REGION_SCENES = {"Himachal Pradesh": "manali", "Goa": "goa", "Kerala": "kerala", "Jammu and Kashmir": "kashmir", "Japan": "japan"}


def planner_scene(destination: str | None = None, region: str | None = None) -> str:
    if destination and destination.endswith(", Japan"):
        return "japan"
    if destination:
        parts = destination.rsplit(", ", 2)
        if len(parts) == 3 and parts[2] == "India":
            city, state, _ = parts
            if city in {"Udaipur", "Varanasi"}:
                return city.lower()
            if city == "Jaipur" and state == "Rajasthan":
                return "jaipur"
            return REGION_SCENES.get(state, "hero")
        return "hero"
    return REGION_SCENES.get(region, "hero")


def planner_header(destination: str | None = None, region: str | None = None) -> str:
    scene = planner_scene(destination, region)
    place, welcome = SCENES[scene]
    return f"""
<header class="planner-hero" data-scene="{scene}" style="--planner-photo: url('{photo(scene)}')">
  <div class="planner-hero-copy">
    <p class="planner-eyebrow">RAAHI / JOURNEY PLANNER</p>
    <h1>Your next story starts here.</h1>
    <p>A destination in mind? Let's find the perfect way to get there.</p>
  </div>
  <p class="planner-photo-label">{place}</p>
</header>
<p class="planner-welcome">{welcome}</p>
"""
