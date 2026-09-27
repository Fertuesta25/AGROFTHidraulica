"""Las acciones del plugin, agrupadas por tema.

`plugin.AgroftHidraulica` hereda de una clase por grupo. Cada una trae solo
métodos: el estado vive en la instancia del plugin, que es la misma para todos,
así que un método de aquí puede llamar a cualquier otro sin saber en qué
archivo está.

Las pruebas que sustituyen un diálogo o un módulo tienen que hacerlo en el
módulo donde se usa: si una acción vive aquí, se parchea aquí.
"""
