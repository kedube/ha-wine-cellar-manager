DOMAIN = "wine_cellar_manager"

PLATFORMS = ["sensor"]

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
# What bottles of the same wine have in common. "window" is both its years. The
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

EVENT_DATA_CHANGED = "wine_cellar_manager_data_changed"
SIGNAL_DATA_CHANGED = f"{DOMAIN}_data_changed"

LANE_FRONT = "front"
LANE_BACK = "back"

LAYOUT_SINGLE = "single"
LAYOUT_STAGGERED = "staggered"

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
