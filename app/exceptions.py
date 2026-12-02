"""Excepciones de dominio para EcoEconomy Analyzer."""


class EcoEconomyError(Exception):
    """Excepcion base para errores controlados de la aplicacion."""


class ConfigurationError(EcoEconomyError):
    """Error producido por configuracion o variables de entorno invalidas."""


class InvalidParameterError(EcoEconomyError):
    """Error producido por parametros de entrada fuera de contrato."""


class DataSourceError(EcoEconomyError):
    """Error al leer, validar o procesar una fuente de datos local."""


class ExternalAPIError(EcoEconomyError):
    """Error de comunicacion o formato al consultar una API externa."""


# Error propio para fallos al consultar el servicio de Gemini.
class GeminiServiceError(ExternalAPIError):
    """Error de autenticacion, cuota, conexion o respuesta vacia en Gemini."""
