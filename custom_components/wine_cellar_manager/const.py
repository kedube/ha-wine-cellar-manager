DOMAIN = "wine_cellar_manager"

PLATFORMS = ["binary_sensor", "calendar", "sensor", "todo"]

STORAGE_VERSION = 2
STORAGE_KEY = f"{DOMAIN}.data"

DEFAULT_TITLE = "Wine Cellar Manager"

# An AI Task entity of Home Assistant that reads the labels. Without one, the
# user's own Gemini key does.
OPTION_AI_TASK_ENTITY = "ai_task_entity"
OPTION_GEMINI_API_KEY = "gemini_api_key"
OPTION_GEMINI_MODEL = "gemini_model"
# Where a barcode is looked up first, a domain (see lookup_site.py).
OPTION_LOOKUP_SITE = "lookup_site"
# Whether the card may look for pictures of a wine on the web (off by default).
OPTION_PICTURE_SEARCH = "picture_search"
# Whether an AI voice assistant may look up bottles (off by default).
OPTION_VOICE = "voice_lookup"
# How often to be reminded of bottles to drink soon: one of REMINDERS.
OPTION_REMINDER = "reminder"
REMINDERS = ("off", "weekly", "monthly")
# Whether to be told when a cellar gets too warm, cold, dry or damp.
OPTION_CLIMATE_ALERTS = "climate_alerts"
# Where those messages go: notify actions. None means Home Assistant itself.
OPTION_NOTIFY = "notify"

DEFAULT_GEMINI_API_KEY = ""
# Used whenever the options hold no model of the user's own choosing, so a new
# default reaches every install that never picked one.
DEFAULT_GEMINI_MODEL = "gemini-3.6-flash"
# Earlier defaults, which older entries stored in their options as if chosen.
FORMER_DEFAULT_GEMINI_MODELS = ("gemini-2.5-flash",)

WS_TYPE_GET_DATA = f"{DOMAIN}/data"
WS_TYPE_SAVE_CELLAR = f"{DOMAIN}/save_cellar"
WS_TYPE_DELETE_CELLAR = f"{DOMAIN}/delete_cellar"
WS_TYPE_SAVE_BOTTLE = f"{DOMAIN}/save_bottle"
WS_TYPE_DELETE_BOTTLE = f"{DOMAIN}/delete_bottle"
WS_TYPE_UPLOAD_LABEL_IMAGE = f"{DOMAIN}/upload_label_image"
WS_TYPE_UPDATE_BOTTLES = f"{DOMAIN}/update_bottles"
WS_TYPE_MOVE_BOTTLES = f"{DOMAIN}/move_bottles"
WS_TYPE_CONSUME_BOTTLES = f"{DOMAIN}/consume_bottles"
WS_TYPE_DELETE_BOTTLES = f"{DOMAIN}/delete_bottles"
WS_TYPE_UPDATE_CONSUMED = f"{DOMAIN}/update_consumed"
WS_TYPE_SAVE_WISH = f"{DOMAIN}/save_wish"
WS_TYPE_DELETE_WISH = f"{DOMAIN}/delete_wish"
WS_TYPE_SAVE_TASTE = f"{DOMAIN}/save_taste"
WS_TYPE_RECOMMEND = f"{DOMAIN}/recommend"
WS_TYPE_IMPORT = f"{DOMAIN}/import"
# What bottles of the same wine have in common. "window" is all its years. The
# vintage comes first: a window only fits bottles of its vintage.
SHARED_DETAILS = (
    "vintage", "producer", "region", "country", "varietal", "wine_type", "price", "window",
    "notes", "serving_temp", "alcohol_pct", "barcode", "saq_url", "image_path",
)

WS_TYPE_REPLACE_LABEL_IMAGES = f"{DOMAIN}/replace_label_images"
WS_TYPE_FIND_LABEL_PICTURES = f"{DOMAIN}/find_label_pictures"
WS_TYPE_MOVE_BOTTLE = f"{DOMAIN}/move_bottle"
WS_TYPE_CONSUME_BOTTLE = f"{DOMAIN}/consume_bottle"
WS_TYPE_RESTORE_BOTTLE = f"{DOMAIN}/restore_consumed_bottle"
WS_TYPE_UNIFIED_ANALYZE = f"{DOMAIN}/unified_analyze"
WS_TYPE_SWAP_BOTTLES = f"{DOMAIN}/swap_bottles"
WS_TYPE_REORDER_CELLARS = f"{DOMAIN}/reorder_cellars"
WS_TYPE_SUBSCRIBE = f"{DOMAIN}/subscribe"

SERVICE_REBUILD_READY = "rebuild_ready"
SERVICE_ADD_BOTTLE = "add_bottle"
SERVICE_CONSUME_BOTTLE = "consume_bottle"
SERVICE_MOVE_BOTTLE = "move_bottle"
SERVICE_GET_BOTTLES = "get_bottles"
SERVICE_RECOMMEND = "recommend"

# Where the card downloads the wine list from (see export_view.py).
EXPORT_URL = "/api/wine_cellar_manager/export.csv"

EVENT_DATA_CHANGED = "wine_cellar_manager_data_changed"
SIGNAL_DATA_CHANGED = f"{DOMAIN}_data_changed"

LANE_FRONT = "front"
LANE_BACK = "back"

LAYOUT_SINGLE = "single"
LAYOUT_STAGGERED = "staggered"

# Why a bottle left the cellar.
CONSUME_REASONS = ("drank", "gift", "cooking", "corked", "broken", "sold", "lost", "other")

# Where a bottle without a slot is: kept somewhere else, or not delivered yet.
PLACE_STORAGE = "storage"
PLACE_ORDERED = "ordered"
PLACES = (PLACE_STORAGE, PLACE_ORDERED)

# What a cellar's sensors should show when its owner set no limits, in °C and %.
DEFAULT_CLIMATE = {
    "temperature_min": 7,
    "temperature_max": 18,
    "humidity_min": 50,
    "humidity_max": 80,
}

WINE_TYPES = {
    "unset",
    "red",
    "white",
    "rosé",
    "sparkling",
    "orange",
    "sweet",
    "other",
}
