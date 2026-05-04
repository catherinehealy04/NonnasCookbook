from enum import StrEnum


class BoundaryKind(StrEnum):
    CP_QUEUE = "CP-Queue"
    CP_CALLBACK = "CP-Callback"
    CP_PUBLIC = "CP-Public"
    IP_INTERNAL = "IP-Internal"
