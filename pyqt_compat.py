# -*- coding: utf-8 -*-
from qgis.PyQt.QtCore import Qt as _Qt
from qgis.PyQt import QtWidgets, QtGui

# Create a shim for Qt that combines base Qt and scoped enums for PyQt6


class QtShim(object):
    def __getattr__(self, name):
        try:
            return getattr(_Qt, name)
        except AttributeError:
            # Try to find it in common scoped enums for PyQt6 strict builds
            for enum_name in [
                'AlignmentFlag', 'ItemFlag', 'CheckState', 'MatchFlag',
                'CursorShape', 'MouseButton', 'DockWidgetArea', 'CaseSensitivity',
                'SortOrder', 'Orientation', 'WindowType', 'ApplicationAttribute',
                'WidgetAttribute', 'TimerType', 'KeyboardModifier'
            ]:
                if hasattr(_Qt, enum_name):
                    enum = getattr(_Qt, enum_name)
                    # Check if it's a member of the enum
                    if hasattr(enum, name):
                        return getattr(enum, name)
            raise AttributeError(f"module 'Qt' has no attribute '{name}'")


# Instantiate the shim
Qt = QtShim()

# Qt Core Enums - these are still useful for direct imports
if hasattr(_Qt, 'ItemFlag'):
    # PyQt6
    ItemFlag = _Qt.ItemFlag
    CheckState = _Qt.CheckState
    MatchFlag = _Qt.MatchFlag
    AlignmentFlag = _Qt.AlignmentFlag
    CursorShape = _Qt.CursorShape
    DockWidgetArea = _Qt.DockWidgetArea
    MouseButton = _Qt.MouseButton
    CaseSensitivity = _Qt.CaseSensitivity
    SortOrder = _Qt.SortOrder
else:
    # PyQt5
    ItemFlag = _Qt
    CheckState = _Qt
    MatchFlag = _Qt
    AlignmentFlag = _Qt
    CursorShape = _Qt
    DockWidgetArea = _Qt
    MouseButton = _Qt
    CaseSensitivity = _Qt
    SortOrder = _Qt

# QtWidgets Enums
# QHeaderView
if hasattr(QtWidgets.QHeaderView, 'ResizeMode'):
    ResizeMode = QtWidgets.QHeaderView.ResizeMode
else:
    ResizeMode = QtWidgets.QHeaderView

# QAbstractItemView
if hasattr(QtWidgets.QAbstractItemView, 'SelectionBehavior'):
    SelectionBehavior = QtWidgets.QAbstractItemView.SelectionBehavior
else:
    SelectionBehavior = QtWidgets.QAbstractItemView

if hasattr(QtWidgets.QAbstractItemView, 'EditTrigger'):
    EditTrigger = QtWidgets.QAbstractItemView.EditTrigger
else:
    EditTrigger = QtWidgets.QAbstractItemView

# QSizePolicy
if hasattr(QtWidgets.QSizePolicy, 'Policy'):
    QSizePolicyPolicy = QtWidgets.QSizePolicy.Policy
else:
    QSizePolicyPolicy = QtWidgets.QSizePolicy

# QToolButton
if hasattr(QtWidgets.QToolButton, 'ToolButtonPopupMode'):
    ToolButtonPopupMode = QtWidgets.QToolButton.ToolButtonPopupMode
else:
    ToolButtonPopupMode = QtWidgets.QToolButton

# QDialogButtonBox
if hasattr(QtWidgets.QDialogButtonBox, 'StandardButton'):
    StandardButton = QtWidgets.QDialogButtonBox.StandardButton
else:
    StandardButton = QtWidgets.QDialogButtonBox

# QPalette
if hasattr(QtGui.QPalette, 'ColorRole'):
    ColorRole = QtGui.QPalette.ColorRole
else:
    ColorRole = QtGui.QPalette
