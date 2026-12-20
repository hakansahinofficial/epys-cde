"""Create tiny synthetic IFC 4.3 models (MM and ST) to test the scripts.

They follow the pilot: basement + 7 storeys, the same project attributes, map zone and
naming pattern. GlobalIds are derived from names, so the output is reproducible.
These models are test data only and never belong in permit/.

Example: python tests/make_test_models.py --out test_models
"""
import argparse
import uuid
from pathlib import Path

import ifcopenshell
import ifcopenshell.guid

STOREYS = [("B01", -3500.0)] + [(f"K{n:02}", n * 3500.0) for n in range(8)]  # millimetres


class Builder:
    def __init__(self, code):
        self.code = code
        self.f = ifcopenshell.file(schema="IFC4X3_ADD2")
        self.f.header.file_name.name = f"{code}_test.ifc"
        self.f.header.file_name.time_stamp = "2026-01-01T00:00:00"

    def root(self, ifc_class, key, **attributes):
        guid = ifcopenshell.guid.compress(uuid.uuid5(uuid.NAMESPACE_URL, f"{self.code}/{ifc_class}/{key}").hex)
        return self.f.create_entity(ifc_class, GlobalId=guid, **attributes)

    def placement(self, parent=None, xyz=(0.0, 0.0, 0.0)):
        axis = self.f.create_entity("IfcAxis2Placement3D", self.f.create_entity("IfcCartesianPoint", xyz))
        return self.f.create_entity("IfcLocalPlacement", parent, axis)

    def box(self, x, y, z):
        f = self.f
        centre = f.create_entity("IfcAxis2Placement2D", f.create_entity("IfcCartesianPoint", (x / 2, y / 2)))
        profile = f.create_entity("IfcRectangleProfileDef", "AREA", None, centre, x, y)
        solid = f.create_entity("IfcExtrudedAreaSolid", profile, None, f.create_entity("IfcDirection", (0.0, 0.0, 1.0)), z)
        shape = f.create_entity("IfcShapeRepresentation", self.context, "Body", "SweptSolid", [solid])
        return f.create_entity("IfcProductDefinitionShape", None, None, [shape])

    def pset(self, element, name, **values):
        """values: Property=("IfcLabel", "EI60")"""
        props = [self.f.create_entity("IfcPropertySingleValue", Name=k, NominalValue=self.f.create_entity(*v))
                 for k, v in values.items()]
        self.define(element, self.root("IfcPropertySet", f"{element.Name}/{name}", Name=name, HasProperties=props))

    def area(self, element, qto, quantity, value):
        q = self.f.create_entity("IfcQuantityArea", Name=quantity, AreaValue=value)
        self.define(element, self.root("IfcElementQuantity", f"{element.Name}/{qto}", Name=qto, Quantities=[q]))

    def define(self, element, definition):
        self.root("IfcRelDefinesByProperties", f"{element.Name}/{definition.Name}",
                  RelatedObjects=[element], RelatingPropertyDefinition=definition)

    def aggregate(self, parent, children):
        self.root("IfcRelAggregates", parent.Name, RelatingObject=parent, RelatedObjects=children)

    def build(self):
        f, code = self.f, self.code
        origin = f.create_entity("IfcAxis2Placement3D", f.create_entity("IfcCartesianPoint", (0.0, 0.0, 0.0)))
        self.context = f.create_entity("IfcGeometricRepresentationContext", None, "Model", 3, 1e-5, origin)
        units = f.create_entity("IfcUnitAssignment", [
            f.create_entity("IfcSIUnit", None, "LENGTHUNIT", "MILLI", "METRE"),
            f.create_entity("IfcSIUnit", None, "AREAUNIT", None, "SQUARE_METRE"),
        ])
        project = self.root("IfcProject", "project", Name="260001", LongName="TEST PROJECT", Phase="Tasarım",
                            RepresentationContexts=[self.context], UnitsInContext=units)
        site_place = self.placement()
        site = self.root("IfcSite", "site", Name=f"{code}-SAH-TEST", ObjectPlacement=site_place,
                         CompositionType="ELEMENT", RefLatitude=(41, 6, 16, 920000), RefLongitude=(29, 1, 21, 0), RefElevation=0.0)
        self.pset(site, "ProjectGlobalPositioning", CRSMapZone=("IfcText", "TM30 (DOM 30°)"))
        building_place = self.placement(site_place)
        building = self.root("IfcBuilding", "building", Name=f"{code}-BNA-TEST", ObjectPlacement=building_place, CompositionType="ELEMENT")
        storeys = []
        for name, elevation in STOREYS:
            place = self.placement(building_place, (0.0, 0.0, elevation))
            storey = self.root("IfcBuildingStorey", name, Name=f"{code}-BNK-{name}", ObjectPlacement=place,
                               CompositionType="ELEMENT", Elevation=elevation)
            storeys.append(storey)
            elements = self.architecture(storey, name) if code == "MM" else self.structure(storey, name)
            self.root("IfcRelContainedInSpatialStructure", name, RelatedElements=elements, RelatingStructure=storey)
        if code == "MM":
            self.door_type()
        self.aggregate(project, [site])
        self.aggregate(site, [building])
        self.aggregate(building, storeys)
        return f

    def architecture(self, storey, level):
        place = storey.ObjectPlacement
        space = self.root("IfcSpace", level, Name=f"MM-MHL-{level}_001", LongName="OFFICE", CompositionType="ELEMENT",
                          PredefinedType="SPACE", ObjectPlacement=self.placement(place, (200.0, 200.0, 0.0)),
                          Representation=self.box(5600.0, 3600.0, 3000.0))
        self.area(space, "Qto_SpaceBaseQuantities", "NetFloorArea", 20.16)
        self.aggregate(storey, [space])
        wall = self.root("IfcWall", level, Name=f"MM-DVR-{level}_001", PredefinedType="PARTITIONING",
                         ObjectPlacement=self.placement(place), Representation=self.box(6000.0, 200.0, 3000.0))
        self.pset(wall, "Pset_WallCommon", FireRating=("IfcLabel", "EI60"), IsExternal=("IfcBoolean", False))
        door = self.root("IfcDoor", level, Name=f"MM-KAP-{level}_001", PredefinedType="DOOR", OverallHeight=2100.0, OverallWidth=900.0,
                         ObjectPlacement=self.placement(place, (1000.0, 50.0, 0.0)), Representation=self.box(900.0, 100.0, 2100.0))
        self.pset(door, "Pset_DoorCommon", FireRating=("IfcLabel", "EI30"), IsExternal=("IfcBoolean", False))
        return [wall, door]

    def door_type(self):
        """Some doors also get the fire rating from their type, as in Revit exports."""
        rating = self.f.create_entity("IfcPropertySingleValue", Name="FireRating", NominalValue=self.f.create_entity("IfcLabel", "EI30"))
        pset = self.root("IfcPropertySet", "door type", Name="Pset_DoorCommon", HasProperties=[rating])
        door_type = self.root("IfcDoorType", "door type", Name="DOOR-EI30", HasPropertySets=[pset],
                              PredefinedType="DOOR", OperationType="SINGLE_SWING_LEFT")
        doors = [d for d in self.f.by_type("IfcDoor") if d.Name[7:10] not in ("B01", "K00", "K01")]
        self.root("IfcRelDefinesByType", "door type", RelatedObjects=doors, RelatingType=door_type)

    def structure(self, storey, level):
        column = self.root("IfcColumn", level, Name=f"ST-KLN-{level}_001", PredefinedType="COLUMN",
                           ObjectPlacement=self.placement(storey.ObjectPlacement), Representation=self.box(400.0, 400.0, 3000.0))
        self.pset(column, "Pset_ColumnCommon", LoadBearing=("IfcBoolean", True))
        return [column]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=Path("test_models"))
    args = parser.parse_args()
    for code in ("MM", "ST"):
        path = args.out / code / f"{code}_test.ifc"
        path.parent.mkdir(parents=True, exist_ok=True)
        Builder(code).build().write(str(path))
        print(f"OK  {path}")


if __name__ == "__main__":
    main()
