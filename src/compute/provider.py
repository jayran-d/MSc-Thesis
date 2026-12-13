from abc import ABC, abstractmethod

from .models import ComputeOffer, OperatingSystem, Region, ServerRequest, ComputeServer


class ComputeProvider(ABC):

    @property
    @abstractmethod
    def name(self) -> str:
        pass

    @abstractmethod
    def get_offers(self) -> list[ComputeOffer]:
        pass

    @abstractmethod
    def get_operating_systems(self, offer: ComputeOffer) -> list[OperatingSystem]:
        pass

    @abstractmethod
    def get_regions(self, offer: ComputeOffer) -> list[Region]:
        pass

    @abstractmethod
    def provision_server(self, request: ServerRequest) -> ComputeServer:
        pass

    @abstractmethod
    def get_servers(self) -> list[ComputeServer]:
        pass

    @abstractmethod
    def get_server(self, server_id: str) -> ComputeServer:
        pass

    @abstractmethod
    def terminate_server(self, server_id: str) -> None:
        pass