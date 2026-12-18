"""Raahi's photo-led discovery page and planner handoffs."""

from base64 import b64encode
from functools import lru_cache
from pathlib import Path

import streamlit as st

ASSETS = Path(__file__).with_name("assets") / "home"
DESTINATIONS = (
    ("Manali", "Mountains are calling", "Somewhere between the peaks, find your peace.",
     "The mountains of Solang Valley near Manali", None, "Himachal Pradesh"),
    ("Goa", "A little closer to paradise", "Less rush. More sunsets.",
     "Sunset on Palolem Beach in Goa", None, "Goa"),
    ("Jaipur", "Every city has a story", "Go somewhere with stories to tell.",
     "The pink sandstone facade of Hawa Mahal in Jaipur", "Jaipur, Rajasthan", None),
    ("Kerala", "Take the scenic route", "Some journeys are meant to be slow.",
     "Houseboats on the backwaters in Alappuzha, Kerala", None, "Kerala"),
)
DESTINATIONS += (
    ("Udaipur", "A city of lakes and stories", "Let the view slow you down.",
     "Baghela Lake in Udaipur", "Udaipur, Rajasthan", None),
    ("Varanasi", "Where every sunrise tells a story", "Discover the beauty of timeless places.",
     "The ghats of Varanasi", "Varanasi, Uttar Pradesh", None),
    ("Kashmir", "A little closer to the clouds", "Find wonder around every corner.",
     "Dal Lake in Kashmir", None, "Jammu and Kashmir"),
    ("Japan", "Tradition meets discovery", "Every street has something to reveal.",
     "A garden in Kyoto, Japan", None, "Japan"),
)
MOODS = (
    ("Mountain escape", "I'd love to plan a mountain getaway. Help me explore suitable destinations and travel options."),
    ("Beach getaway", "I want to plan a relaxing beach trip. Help me find suitable destinations."),
    ("City adventure", "I want to explore a new city. Help me plan a journey."),
    ("A spontaneous trip", "I am open to destination ideas. Help me plan an affordable trip."),
)


@lru_cache
def photo(name: str) -> str:
    data = b64encode((ASSETS / f"{name}.webp").read_bytes()).decode("ascii")
    return f"data:image/webp;base64,{data}"


def open_planner(*, destination: str | None = None, region: str | None = None,
                 mood: str | None = None) -> None:
    st.session_state.page = "planner"
    # Every homepage entry, including the general action, starts a new trip.
    st.session_state.discovery = (destination, region, mood)


def show_homepage() -> None:
    with st.container(key="travel_home"):
        with st.container(key="travel_hero"):
            st.html(f"""
<div class="home-hero-art" style="--hero-photo: url('{photo('hero')}')" aria-hidden="true"></div>
<header class="home-headline">
  <p class="home-wordmark">RAAHI</p>
  <p class="home-tagline">Many agents. One journey.</p>
  <h1>The world is waiting.<br>Where to next?</h1>
  <p class="home-lede">Every journey begins with a little curiosity. Tell Raahi where you're
    dreaming of going, and we'll help you find a way.</p>
</header>
""")
            with st.container(key="hero_actions"):
                plan, explore = st.columns(2)
                plan.button("Plan my journey", type="primary", on_click=open_planner, width="stretch")
                explore.html('<a class="home-explore" href="#destinations">Explore destinations</a>')
            st.html('<p class="hero-location">Leh, Ladakh</p>')

        st.html("""
<section id="destinations" class="home-section">
  <h2>Places worth getting lost in.</h2>
  <p>Mountains, beaches, old cities or somewhere completely unexpected.
    Your next story could begin anywhere.</p>
</section>
""")
        st.html('<nav class="carousel-arrows" aria-label="Destination carousel"><button type="button" data-step="-1" aria-label="Previous destinations">&#8592;</button><button type="button" data-step="1" aria-label="Next destinations">&#8594;</button></nav>')
        with st.container(key="discovery_grid"):
            for column, (name, title, quote, alt, target, region) in zip(st.columns(8), DESTINATIONS):
                with column, st.container(key=f"destination_{name.lower()}"):
                    st.html(f"""
<div class="destination-story">
  <img src="{photo(name.lower())}" alt="{alt}" loading="lazy" width="680" height="440">
  <div><h3>{name}</h3><p>{title}</p><q>{quote}</q></div>
</div>
""")
                    st.button(f"Plan for {name}", key=f"plan_{name.lower()}", width="stretch",
                              on_click=open_planner, kwargs={"destination": target, "region": region})

        st.html(Path(__file__).with_name("carousel.html"), unsafe_allow_javascript=True)
        st.html("""
<blockquote class="home-quote">Not every journey needs a reason. Sometimes, you just need to go.</blockquote>
<section class="home-section"><h2>What kind of journey are you in the mood for?</h2></section>
""")
        with st.container(key="mood_grid"):
            for column, (name, prompt) in zip(st.columns(4), MOODS):
                column.button(name, key=f"mood_{name}", width="stretch", on_click=open_planner,
                              kwargs={"mood": prompt})
        st.caption("[Image credits](https://github.com/aaryandiwan/Raahi/blob/main/docs/IMAGE_CREDITS.md)")
