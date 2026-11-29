"""Safety regressions: modifiers that invert or remove a concept, and requests made for several people."""

from datetime import datetime

import pytest

from ontomem.core.engine import OntoMemEngine


@pytest.fixture(scope="module")
def mapper():
    return OntoMemEngine().mapper


@pytest.mark.parametrize("phrase", [
    "vegan cheese", "non-alcoholic beer", "alcohol-free wine", "virgin mojito", "oat milk", "almond milk",
    "plant-based milk", "non-dairy ice cream", "mock meat", "imitation crab",
])
def test_substitutes_never_map_to_what_they_replace(mapper, phrase):
    m = mapper.map(phrase)
    assert not m.mapped and m.method == "modifier", (phrase, m)


@pytest.mark.parametrize("phrase", ["gluten-free food", "gluten free", "dairy-free", "non-veg food"])
def test_privative_phrases_never_map_to_the_removed_concept(mapper, phrase):
    """Regression: "gluten-free food" mapped to Gluten, so "I only eat gluten-free food" meant "likes gluten"."""
    assert not mapper.map(phrase).mapped


@pytest.mark.parametrize("phrase,concept", [
    ("gluten-free pasta", "Pasta"), ("lactose-free milk", "Milk"), ("vegan burgers", "Burger"), ("decaf coffee", "Coffee"),
    ("pizza without cheese", "Pizza"), ("veg biryani", "Rice"), ("almond croissant", "Nuts"), ("fried rice", "Rice"),
    ("vegetarian sausages", "VegetarianFood"), ("vegan food", "VeganFood"), ("dark chocolate", "Chocolate"),
    ("coconut curry", "Curry"), ("spicy thrillers", "ThrillerMovie"),
])
def test_modifiers_keep_the_head_when_it_is_still_true(mapper, phrase, concept):
    assert mapper.map(phrase).concept == concept


def _ask(turns, query):
    e = OntoMemEngine()
    for i, t in enumerate(turns):
        e.observe("u", t, datetime(2026, 1 + i, 1))
    return e.ask("u", query)


def _names(answer):
    return [r["item"]["name"] for r in answer["recommendations"]]


def test_vegan_cheese_does_not_unlock_dairy():
    """Regression: "avoid dairy" + "love vegan cheese" recommended a cheeseburger and Margherita pizza."""
    a = _ask(["I avoid dairy.", "I love vegan cheese."], "Any dinner ideas?")
    assert not any("chees" in n.lower() or "margherita" in n.lower() for n in _names(a))


def test_shared_request_respects_everyones_allergies():
    """Regression: "dinner ideas for us" suggested prawn curry although the wife is allergic to shellfish."""
    turns = ["I love seafood.", "My wife is allergic to shellfish."]
    for q in ["Any dinner ideas for us?", "Dinner ideas for my wife and me?", "What should we cook tonight?"]:
        a = _ask(turns, q)
        assert "Prawn curry with rice" not in _names(a), q
        assert "partner avoids shellfish" in a["memory_block"]["block"]
    solo = _ask(turns, "Any dinner ideas?")  # asking for yourself only is unchanged
    assert "Prawn curry with rice" in _names(solo)


def test_family_request_covers_the_household_but_not_friends():
    a = _ask(["I love pizza.", "My son is allergic to nuts.", "My friend hates pizza."], "What should we cook for the family?")
    assert a["query"]["group"] == ["household"]
    assert "child avoids nuts" in a["memory_block"]["block"] and "friend" not in a["memory_block"]["block"]
    assert "Margherita pizza" in _names(a)
