"""Pennsylvania's Earned Income Tax and Local Services Tax register (#1691).

WRITTEN BY scripts/gen_pa_local_register.py FROM THE STATE'S OWN FILE. Do not
edit it by hand: get the state's file again and run the script.

One line per PSD code, tab-separated, in COLUMNS' order; the three collector
columns are positions in COLLECTORS, or blank. Read it through
app.services.local_tax_register."""

SOURCE = {
    "state": "PA",
    "title": "EIT / PIT / LST Tax Registers (Official)",
    "publisher": "Pennsylvania Department of Community and Economic Development",
    "url": "https://apps.dced.pa.gov/munstats-public/ReportToPdf.aspx?report=EitWithCollector_Dyn_Excel&paramList=O;2027",
    "year": 2027,
    "effective": "2027-01-01",
    "retrieved": "2026-12-22",
    "sha256": "8eaeba5063137ce51aba4e71b005ff91acb89fefc1d5686e5aa2ecab447e56d2",
    "rows": 2624,
}

COLUMNS = (
    "psd",
    "county",
    "municipality",
    "school_district",
    "nonresident_eit",
    "municipal_resident_eit",
    "school_district_eit",
    "municipal_eit_exempt_under",
    "school_district_eit_exempt_under",
    "municipal_lst",
    "school_district_lst",
    "municipal_lst_exempt_under",
    "school_district_lst_exempt_under",
    "eit_collector",
    "municipal_lst_collector",
    "school_district_lst_collector",
    "tax_collection_district",
)

COLLECTOR_COLUMNS = (
    "name",
    "address1",
    "address2",
    "address3",
    "city",
    "state",
    "zip",
    "web",
)

# fmt: off
COLLECTORS = (
    ('Berkheimer Tax Administrator', '50 North Seventh Street', '', '', 'Bangor', 'PA', '18013', 'http://www.hab-inc.com'),
    ('York Adams Tax Bureau', '1405 North Duke Street', 'PO Box 15627', '', 'York', 'PA', '17405', 'www.yatb.com'),
    ('Keystone Collections Group', '546 Wendel Road', '', '', 'Irwin', 'PA', '15642', 'www.keystonecollects.com'),
    ('Lancaster County Tax Collection Bureau', '1845 William Penn Way', '', '', 'Lancaster', 'PA', '17601', 'www.lctcb.org'),
    ('Berks Earned Income Tax Bureau', '1125 Berkshire Blvd', 'Suite 115', '', 'Wyomissing', 'PA', '19610', 'http://berkseit.com'),
    ('Jerry Barber', 'One West Providence Road', '', '', 'Aldan', 'PA', '19018', ''),
    ('Capital Tax Collection Bureau', '8391 Spring Rd Suite 3', '', '', 'New Bloomfield', 'PA', '17068', 'www.captax.com'),
    ('Melinda E. Farrington', '121 Allegheny Church Road', '', '', 'Parker', 'PA', '16049', ''),
    ('Blair County Tax Bureau', 'PO Box 307', 'Suite 103', '', 'Duncansville', 'PA', '16635', 'www.blairtax.org'),
    ('Blair County Tax Collection Bureau', 'PO Box 307', 'Suite 103', '', 'DUNCANSVILLE', 'PA', '16635', 'http://www.blairtax.org'),
    ('J. P. Harris Associates, LLC', 'P.O Box 226', '', '', 'Mechanicsburg', 'PA', '17055', 'http://jpharrisassociates.com'),
    ('J. P. Harris Associates, LLC', 'P.O. Box 226', '', '', 'Mechanicsburg', 'PA', '17055', 'http://jpharrisassociates.com'),
    ('Berkheimer-Erie', '3608 W 26th St', '', '', 'Erie', 'PA', '16506', 'http://www.hab-inc.com'),
    ('Franklin County Area Tax Bureau', '306 North 2nd Street', '', '', 'Chambersburg', 'PA', '17201-1613', 'www.fcatb.org'),
    ('York Adams Tax Bureau-Gettysburg Office', '240 West St', '', '', 'Gettysburg', 'PA', '17325-4374', 'http://www.yatb.com'),
    ('Sharon Gibbons', '161 Ropers View Road', '', '', 'Vintondale', 'PA', '15961', ''),
    ('Sharon Gibbons', '161 Ropers Road', '', '', 'Vinondale', 'PA', '15961', ''),
    ('JOSEPH G. PUET', 'CITH HALL', '1829 FIFTH AVENUE', '', 'ARNOLD', 'PA', '15068', ''),
    ('ASHVILLE BOROUGH', '109 Hickory Street', 'PO Box 165 ,', '', 'ASHVILLE', 'PA', '16613', ''),
    ('Deborah Walden', '72 Turner Street', '', '', 'Austin', 'PA', '16720', ''),
    ('Cheri L. Aungst', 'P.O. Box 402', '', '', 'Avis', 'PA', '17721', ''),
    ('Michele Miketa', 'Borough of Baden', '149 State Street', '', 'Baden', 'PA', '15005', ''),
    ('Amy Fodor', 'Borough of Baden', '149 State Street', '', 'Baden', 'PA', '15005', ''),
    ('Berkheimer', '1 Outlet Lane', 'Suire 209A', '', 'Lock Haven', 'PA', '17745', ''),
    ('Jordan Tax Service', '102 Rahway Road', '', '', 'McMurray', 'PA', '15317', 'www.jordantax.com'),
    ('J.P. Harris Associates, LLC', 'Municipal and School Tax Accounts', 'P.O. Box 226', '', 'Mechanicsburg', 'PA', '17055', ''),
    ('J. P. Harris Associates, LLC', 'PO Box 226', '', '', 'Mechanicsburg', 'PA', '17055', ''),
    ('Berkheimer Tax Administrator', '1883 Jury Road', '', '', 'Pen Argyl', 'PA', '18072', 'http://www.hab-inc.com'),
    ('Donna Little', '33 Wilderness Lane', '', '', 'Mahaffey', 'PA', '15757', ''),
    ('Centre Tax Agency', '243 South Allen Street', 'PO Box 437', '', 'State College', 'PA', '16804', 'http://www.statecollegepa.us'),
    ('STATE COLLEGE BOROUGH TAX OFFICE', 'MUNICIPAL BUILDING', '243 SOUTH ALLEN STREET', '', 'STATE COLLEGE', 'PA', '16801', 'http://statecollegepa.us'),
    ('e-Collect+', '804 Fayette Street', '', '', 'Conshohocken', 'PA', '19428', ''),
    ('ANNE MARIE BOLTZ', '2637 SOUTH PINE GROVE STREET', '', '', 'LEBANON', 'PA', '17046', 'http://www.betheltwpleb.org'),
    ('Debbie Rotell', '344 Hill St.', '', '', 'Peckville', 'PA', '18452', ''),
    ('York Adams Tax Bureau-Gettysburg Office', '240 West Street', '', '', 'Gettysburg', 'PA', '17325', 'http://www.yatb.com'),
    ('BRACKENRIDGE BOROUGH', '1000 BRACKENRIDGE AVENUE', '', '', 'BRACKENRIDGE', 'PA', '15014', ''),
    ('Kristy Dickert', '350 Habicht Street', '', '', 'Johnstown', 'PA', '15906', ''),
    ('Southwest Regional Tax Bureau', 'One Centennial Way', '', '', 'Scottdale', 'PA', '15683', 'http://www.swrtb.org'),
    ('GLORIA L. MITCHELL', 'P. O. BOX 290', '', '', 'BRUSH VALLEY', 'PA', '15720', ''),
    ('Gloria Mitchell', 'PO Box 290', '', '', 'Brush Valley', 'PA', '15720', ''),
    ('Lauren Sombronski', '1882 River Rd', '', '', 'Vintondale', 'PA', '15961', ''),
    ('Laren Sombronski', '1882 River Road', '', '', 'Vintondale', 'PA', '15961', ''),
    ('Jenica Myers', '690 Glenwood Avenue', '', '', 'Glen Campbell', 'PA', '15742', ''),
    ('Jenica Myers', '690 Glenwood Ave', '', '', 'Glen Campbell', 'PA', '15742', ''),
    ('Nicole Simeti-Bitting', '138 Clovershire Drive', '', '', 'Nazareth', 'PA', '18064', 'http://www.bushkilltownship.com'),
    ('Carol Driskel', 'P.O. Box 404', '', '', 'Ebensburg', 'PA', '15931', ''),
    ('Cambridge Springs Borough', '161 Carringer Street', '', '', 'Cambridge Springs', 'PA', '16403', ''),
    ('Cumberland County Tax Bureau', '21 Waterford Drive, Suite 201', '', '', 'Mechanicsburg', 'PA', '17050', 'www.cumberlandtax.org'),
    ('Samuel Sottile', 'P.O. Box 307', '140 E. Carroll Street', '', 'Carrolltown', 'PA', '15722', 'http://www.carrolltown.pa.us/borough'),
    ('Berkheimer-Berwick', '121 E Second St', '', '', 'Berwick', 'PA', '18603-9806', 'http://www.hab-inc.com'),
    ('KALIE R. ZABROSKY', '515 WEST THIRD STREET', '', '', 'WILLIAMSBURG', 'PA', '16693', ''),
    ('Teresa L Hibbs', '3652 New Berlin Hwy', '', '', 'Middleburg', 'PA', '17842', 'http://Sny-Centertwp.org'),
    ('Ann L. Napora', '271 Central Avenue', '', '', 'CENTRAL CITY', 'PA', '15926', ''),
    ('Berkheimer-Bangor', '50 N 7th St', '', '', 'Bangor', 'PA', '18013', 'http://www.hab-inc.com/'),
    ('State College Borough', '243 South Allen Street', '', '', 'State College', 'PA', '16801', 'www.statecollegepa.us'),
    ('e-Collect Plus, LLC', '804 Fayette Street', '', '', 'Conshohocken', 'PA', '19428', ''),
    ('Joanne M. Culbertson', '104 North Abington Road', '', '', 'Clarks Green', 'PA', '18411', 'http://www.clarksgreen.info'),
    ('Janice Brown', 'Clarks Green Borough', '104 N Abington Rd', '', 'Clarks Green', 'PA', '18411', 'http://WWW.CLARKSGREEN.ORG'),
    ('Kimberly K. Alexander', '204 West Blind Road', '', '', 'Montgomery', 'PA', '17752', ''),
    ('Borough of Cochranton', '109 E. Adams Street', 'PO Box 66', '', 'COCHRANTON', 'PA', '16314', 'http://www.cochrantonboro.org'),
    ('Michelle Sarlouis', '1167 Frankstown Road', '', '', 'Johnstown', 'PA', '15902', ''),
    ('York Adams Tax Bureau-York Office', '1405 N. Duke St', 'PO Box 15627', '', 'York', 'PA', '17405-0156', 'http://www.yatb.com'),
    ('Lori Gorton', '10510 Whittaker Road', '', '', 'Albion', 'PA', '16401', ''),
    ('Deana D. Seitz', '906 Washington St.', 'P.O. Box 288', '', 'Conneautville', 'PA', '16406', ''),
    ('Tri-State Financial Group, LLC', '408 East Fourth St., Suite 207', 'PO Box 38', '', 'Bridgeport', 'PA', '19405', 'http://www.tfgtax.com'),
    ('Sandy Walp', '421 Pond Hill Mtn Road', '', '', 'Wapwallopen', 'PA', '18660', ''),
    ('Danville Area Earned Income Tax Office', '24 E Mahoning St', 'PO Box 52', '', 'Danville', 'PA', '17821', 'www.danveito.com'),
    ('Marlene Gunther', '59 Steltz Road', '', '', 'Danville', 'PA', '17821', ''),
    ('Nila L. Force', '583 Johnson Road', '', '', 'GRASSFLAT', 'PA', '16839', ''),
    ('Nila L. Force', '583 Johnson Road', 'Box 242', '', 'Grassflat', 'PA', '15642', ''),
    ('Jeffry P. Deutsch', '104 S 7th Street', '', '', 'Coplay', 'PA', '18037', ''),
    ('Laura Cook', '9940 Bateman Avenue', '', '', 'Cranesville', 'PA', '16410', ''),
    ('Kathy Leer', '207 Betz Rd', '', '', 'Sidman', 'PA', '15955', ''),
    ('HAB-LST (Berkheimer Tax Innovations)', 'P.O. Box 25156', '', '', 'Lehigh Valley', 'PA', '18002', 'http://www.hab-inc.com'),
    ('Conemaugh Valley School District', '1340 William Penn Avenue', '', '', 'Johnstown', 'PA', '15906', ''),
    ('Deborah Morgart', '706 Messenger St', '', '', 'Johnstown', 'PA', '15902', ''),
    ('Kristy Hart', 'Municipal Building', '463 Mill St', '', 'Danville', 'PA', '17821', 'http://danvilleboro.org'),
    ('Municipal Resource Recovery', 'PO Box 1391', '', '', 'Media', 'PA', '19063', 'http://www.mrrsllc.com'),
    ('Jean Smith', '75 Cherry Street (Rear)', 'PO Box 55', '', 'Dewart', 'PA', '17730', ''),
    ('Berkheimer-Derry', '403 S 3rd Street', 'Second Floor, Suite B', '', 'Youngwood', 'PA', '15697', 'http://www.hab-inc.com'),
    ('JOANNE BETZ', '690 WASHINGTONVILLE RD', '', '', 'DANVILLE', 'PA', '17821', ''),
    ('Brandie Sherry', '7806 Bridge St', 'Suite 101', '', 'Driftwood', 'PA', '15832', ''),
    ('Dottie Mertz', '2655 Euclid Ave', '', '', 'DuBoistown', 'PA', '17702', ''),
    ('York Adams Tax Bureau-York Office', '1415 N Duke St', 'PO Box 15627', '', 'York', 'PA', '17405-0156', 'http://www.yatb.com/'),
    ('Victoria Hritz', '355 First Street', '', '', 'Conemaugh', 'PA', '15909', ''),
    ('East Franklin Township', 'Carla J. Scholl, LST Collector', '106 Cherry Orchard Ave', '', 'Kittanning', 'PA', '16201', 'http://eastfranklintownship.com'),
    ('Borough of East Greenville', '206 Main Street', '', '', 'East Greenville', 'PA', '18041', 'http://www.egreenville.org'),
    ('DIANE FIGG', '314 PORTER AVENUE', '', '', 'SCOTTDALE', 'PA', '15683', ''),
    ('Diane Figg, CPA', '314 Porter Avenue', '', '', 'Scottsdale', 'PA', '15683', ''),
    ('BOROUGH OF EAST PETERSBURG', '6076 PINE STREET, SUITE A', '', '', 'EAST PETERSBURG', 'PA', '17520-0176', 'http://www.eastpetersburgborough.org'),
    ('Debra Ahern', '2 Sixth Street', '', '', 'East Rochester', 'PA', '15074', ''),
    ('Debrah Ahern', 'East Rochester Borough Bldg', '760 Spruce Street', '', 'East Rochester', 'PA', '15074', ''),
    ('East Taylor Township', '2402 William Penn Avenue', '', '', 'Johnstown', 'PA', '15909', ''),
    ('Diane Wentz', '2402 William Penn Avenue', '', '', 'Johnstown', 'PA', '15909', ''),
    ('Charlene Remillard', '300 W. High St', '', '', 'Ebensburg', 'PA', '15931', 'http://www.ebensburgpa.com'),
    ('Charlene Remillard', '300 W High St', '', '', 'Ebensburg', 'PA', '15931', ''),
    ('Janice K Anderson', '117 Mt Carmel Dr', '', '', 'South Fork, PA', 'PA', '15956', ''),
    ('PARTICIA BERNARD', '662 THIRD AVENUE', '', '', 'HASTINGS', 'PA', '16646', ''),
    ('Jennifer Schaeffer', 'P.O. BOX 85', '', '', 'ELDERTON', 'PA', '15736', ''),
    ('Keystone', '546 Wendel Road', '', '', 'Irwin', 'PA', '15642-0225', ''),
    ('Karen Christner', '604 Graff Street', '', '', 'Everson', 'PA', '15631', ''),
    ('CYNTHIA DELISSIO', '5951 JOHNSON AVENUE', '', '', 'EXPORT', 'PA', '15632', ''),
    ('CINDY DELISSIO', '5951 JOHNSON AVE', '', '', 'EXPORT', 'PA', '15632', ''),
    ('Keri E Carey', 'Fairfield Township', '834 Fairfield Church Road', '', 'Montoursville', 'PA', '17754-8295', 'http://www.fairfieldlycoming.org'),
    ('Berkheimer - Erie', '3608 W 26th St', '', '', 'Erie', 'PA', '16506', 'http://www.hab-inc.com'),
    ('BETSY REUKAUF', 'Falls Township', '450 Lincoln Highway', '', 'FAIRLESS HILLS', 'PA', '19030', 'http://WWW.FALLSTWP.COM'),
    ('Jeremy Fedorchak', '100 Laura Lane', '', '', 'SIMPSON', 'PA', '18407', ''),
    ('Dawn Null', 'Borough of Ferndale', '109 Station St', '', 'Johnstown', 'PA', '15905', ''),
    ('Karen B. Shipton', '369 McClelland Road', '', '', 'Mercer', 'PA', '16137', ''),
    ('Karen Shipton', '369 McClelland Road', '', '', 'Mercer', 'PA', '16137', ''),
    ('G.H. Harris', 'P.O. Box 216', '', '', 'Dallas', 'PA', '18612', ''),
    ('BOROUGH OF FOREST HILLS', '4400 GREENSBURG PIKE', '', '', 'PITTSBURGH', 'PA', '15221', 'http://www.foresthillspa.gov'),
    ('Thomas Alexander', '1271 Wyoming Ave.', '', '', 'Forty Fort', 'PA', '18704', 'http://fortyfort.org'),
    ('Thomas Alexander', 'Forty Fort Borough Building', '1271 Wyoming Ave.', '', 'Forty Fort', 'PA', '18704', ''),
    ('FOSTER TOWNSHIP', '1185 EAST MAIN STREET', '', '', 'BRADFORD', 'PA', '16701', 'http://www.fostertownship.jimdo.com'),
    ('Shandra Allar', '111 Maryland Street', '', '', 'Donaldson', 'PA', '17981', ''),
    ('Berkheimer Tax Administrator', '50 N 7th St', '', '', 'Bangor', 'PA', '18013', ''),
    ('Freeburg Borough', '11 East Church Street', 'P O Box 308', '', 'Freeburg', 'PA', '17827', 'http://freeburgborough.com'),
    ('Amanda Sepiol', '32 Adams Street', '', '', 'Galeton', 'PA', '16922', ''),
    ('J. P. Harris Associates, LLC.', 'P.O. Box 226', '', '', 'Mechanicsburg', 'PA', '17055', 'http://jpharrisassociates.com'),
    ('Karen Giebfried', '721 E Oakmont Blvd', '', '', 'Johnstown', 'PA', '15904-1709', ''),
    ('Christy Allison', 'P.O.Box 22', '', '', 'Georgetown', 'PA', '15043', ''),
    ('Sonya Mazak', '962 Ice Pond Road', '', '', 'Leechburg', 'PA', '15656', ''),
    ('Jenica Myers', '690 Glenwood Ave.', '', '', 'GLEN CAMPBELL', 'PA', '15742', ''),
    ('Jennifer Webb', '41 Circle Drive', '', '', 'Glen Rock', 'PA', '17327', ''),
    ('Theresa J. Sidor', '24 Franklin St, Glendon', '', '', 'Easton', 'PA', '18042-6805', ''),
    ('Borough of Glendon', '4th & Franklin Sts GL', '', '', 'Easton', 'PA', '18042', ''),
    ('KEYSTONE COLLECTIONS', 'PO Box 559, Irwin, PA 15642', '', '', 'IRWIN', 'PA', '15642', 'http://KEYSTONECOLLECTS.COM'),
    ('HAB-LST Berkheimer', 'PO BOX 25156', '', '', 'Lehigh Valley', 'PA', '18002-5156', 'http://www.hab-inc.com'),
    ('Mary Beth Speigle', '240 Spring Rd.', '', '', 'Morrisdale', 'PA', '16858', ''),
    ('Mary Beth Speigle', '240 Spring Road', '', '', 'Morrisdale', 'PA', '16858', ''),
    ('Dauphin County Treasurer', '101 Market Street', '', '', 'Harrisburg', 'PA', '17101', ''),
    ('Patty Ferringer Houck', '770 Hill Road', '', '', 'Commodore', 'PA', '15729', ''),
    ('Patty Ferringer Houck', '770 Hill Road', '', '', 'Commodore', 'PA', '15728', ''),
    ('Jodi Willow', '18084 Russell Rd', '', '', 'Allenwood', 'PA', '17810', ''),
    ('Matthew Fischer', 'PO Box 47', '', '', 'Grove City', 'PA', '16127', 'http://gctaxoffice.com'),
    ('Matthew Fischer', 'P.O. Box 47', '', '', 'Grove City', 'PA', '16127', 'http://gctaxoffice.com'),
    ('Tri-State Financial Group LLC', '408 East Fourth Street, Suite 207', 'PO Box 38', '', 'Bridgeport', 'PA', '19405', 'http://www.tfgtax.com'),
    ('Borough Treasurer', '958 Main St', '', '', 'Honesdale', 'PA', '18431', ''),
    ('Hughesville Borough', '147 South Fifth street', '', '', 'Hughesville', 'PA', '17737', 'https://www.hughesvillepa.org'),
    ('Lindsay Watkins', '521 Murphy St', '', '', 'Hyde Park', 'PA', '15641', ''),
    ('Teresa Smart', 'P O Box 249', '1620-B Midland Beaver Road', '', 'Industry', 'PA', '15052', ''),
    ('Robin Legal', 'P.O. Box 36', '', '', 'Jackson Center', 'PA', '16133', ''),
    ('Robin Legal', 'PO Box 36', '', '', 'Jackson Center', 'PA', '16133', ''),
    ('JACKSON TOWNSHIP LST COLLECTOR', 'C/O AUDREY MAURER', '145 JACKSON TOWNSHIP ROAD', '', 'HERNDON', 'PA', '17830-9731', ''),
    ('Donna Adams', '512 Spring Street', '', '', 'Jamestown', 'PA', '16134', ''),
    ('Stacey Erdely', '340 Brownsville Road', '', '', 'Fayette City', 'PA', '15438', ''),
    ('STACEY ERDELY', 'P.O. BOX 156', '', '', 'GRINDSTONE', 'PA', '15442', ''),
    ('JEAN LUPINI', '395 LANE STREET', '', '', 'JESSUP', 'PA', '18434', ''),
    ('Amanda Wooster, Tax Collector', 'PO Box 206', '', '', 'Karthaus', 'PA', '16845', ''),
    ('AMANDA WOOSTER', '263 POTTERSDALE ROAD', '', '', 'KARTHAUS', 'PA', '16845', ''),
    ('Taylor Rittberg', '7160 Route 46', '', '', 'Smethport', 'PA', '16749', 'http://keatingtwp.com'),
    ('KISTLER BOROUGH', '390 CEDAR ST', '', '', 'MOUNT UNION', 'PA', '17066', ''),
    ('TAMRA J. BLACK', '120 BEAVER DRIVE', '', '', 'LEWIS RUN', 'PA', '16738', ''),
    ('City of Latrobe', '901 Jefferson Street', 'PO Box 191', '', 'Latrobe', 'PA', '15650', 'http://cityoflatrobe.com'),
    ('CITY OF LATROBE, REVENUE DEPT.', '901 JEFFERSON STREET', 'P.O. BOX 191', '', 'LATROBE', 'PA', '15650', ''),
    ('Thomas Belcastro', '373 Beaver Street', 'Suite A', '', 'Leetsdale', 'PA', '15056', 'http://www.leetsdaleboro.net'),
    ('Berkheimer', 'PO Box 25156', '', '', 'Lehigh Valley', 'PA', '18002', 'http://www.hab-inc.com'),
    ('Berkheimer-Bloomsburg', '18 Sherwood Dr', '', '', 'Bloomsburg', 'PA', '17815-1700', 'http://www.hab-inc.com'),
    ('BOROUGH OF LEWIS RUN', '60 MAIN STREET', 'PO BOX 265', '', 'LEWIS RUN', 'PA', '16738', ''),
    ('BOROUGH OF LIBERTY', '2921 LIBERTY WAY', '', '', 'MCKEESPORT', 'PA', '15133', 'http://libertyborough.com'),
    ('J. P. Harris & Associates', 'PO Box 226', '', '', 'Mechanicsburg', 'PA', '17055-1363', ''),
    ('Jamie Leber', "45 Abe's Way", '', '', 'Elizabeth', 'PA', '15131', 'http://www.lincolnborough.com'),
    ('Linesville Borough', 'PO Box 145', '', '', 'Linesville', 'PA', '16424', 'https://linesvilleboro.org/'),
    ('Altoona Area School District Tax Office', 'PO Box 1967', '', '', 'Altoona', 'PA', '16603', ''),
    ('ALTOONA AREA SCHOOL DISTRICT', 'Tax Office,', 'P.O. BOX 1967', '', 'Altoona', 'PA', '16603', ''),
    ('Ann Trunzo', '29 Howe St', '', '', 'Coal Center', 'PA', '15423', ''),
    ('Veronica Clites', '129 Clair Ave,', '', '', 'Johnstown', 'PA', '15902', ''),
    ('J. P. Harris Assoc.', 'P.O Box 226', '', '', 'Mechanicsburg', 'PA', '17055', ''),
    ('Frank Trozzi', 'City of Lower Burrell', '2800 Bethel St', '', 'Lower Burrell', 'PA', '15068', ''),
    ('LOWER MERION TOWNSHIP', 'CFO - LST COLLECTOR', '75 EAST LANCASTER AVENUE', '', 'ARDMORE', 'PA', '19003-2323', 'http://www.lowermerion.org'),
    ('LOWER MERION TOWNSHIP', 'TOWNSHIP MANAGER', '75 EAST LANCASTER AVENUE', '', 'ARDMORE', 'PA', '19003-2376', ''),
    ('Lower Nazareth Tax Office', '623 Municipal Dr', '', '', 'Nazareth', 'PA', '18064', 'http://www.lowernazareth.com'),
    ('K LEIGH KRILOSKY', '456 BANNING ROAD', '', '', 'DAWSON', 'PA', '15428', ''),
    ('Lower Yoder Township', '128 J STREET', '', '', 'JOHNSTOWN', 'PA', '15906', ''),
    ('Lower Yoder Township', '128 J Street', '', '', 'Johnstown', 'PA', '15906', ''),
    ('Berkheimer', '50 N 7th St', '', '', 'Bangor', 'PA', '18013', 'http://www.hab-inc.com/'),
    ('Dorothy White Mertz', '2132 Northway Road', '', '', 'Williamsport', 'PA', '17701', ''),
    ('Kimberly Sinnamond', 'PO Box 122', '', '', 'Emporium', 'PA', '15834', ''),
    ('John Lohman', 'PO Box 16', '', '', 'Luzerne', 'PA', '18709', ''),
    ("Dauphin County Treasurer's Office", '101 Market Street', 'Room 105', '', 'Harrisburg', 'PA', '17101', ''),
    ('Tina Wright', '219 Panther Alley', '', '', 'Mahaffey', 'PA', '15757', ''),
    ('Mahoning Township', '2175 Blakeslee Blvd Drive West', '', '', 'Lehighton', 'PA', '18235', ''),
    ('Michael Radakovich', 'P.O. Box 485', '', '', 'Manor', 'PA', '15665', ''),
    ('Michael Radakovich', 'PO Box 485', '', '', 'Manor', 'PA', '15665', ''),
    ('Jody L. Shaffner', '111 East Market Street', '', '', 'Marietta', 'PA', '17547', 'http://www.boroughofmarietta.com'),
    ('Marietta Boro', '111 EAST MARKET STREET', '', '', 'MARIETTA', 'PA', '17547', 'http://boroughofmarietta.com'),
    ('Tri-State Financial Group, LLC', '408 East Fourth Street, Suite 207', 'PO Box 38', '', 'Bridgeport', 'PA', '19405', 'http://www.tfgtax.com'),
    ('City of Meadville', 'M. Michelle Sampson', '894 Diamond Park', '', 'Meadville', 'PA', '16335-2603', 'http://cityofmeadville.org'),
    ('SUZANNE CARTER BARNER', 'PO BOX 532', '', '', 'MERCER', 'PA', '16137', ''),
    ('Suzanne Carter Barner', 'P.O. Box 532', '107 West Venango Street', '', 'MERCER', 'PA', '16137', ''),
    ('Elizabeth Paige', 'Middleburg Borough Office', '13 North Main Street', '', 'Middleburg', 'PA', '17842-1007', ''),
    ('Doris Fisher', '566 Foster Rd', '', '', 'Utica', 'PA', '16362', ''),
    ('Monroe Township', '39 Municipal Drive', '', '', 'Selinsgrove', 'PA', '17870', 'http://www.monroetwpsnydercopa.com'),
    ('Pat Fulkerson, Tax Collector', 'Municipality of Monroeville', '2700 MONROEVILLE BOULEVARD', '', 'MONROEVILLE', 'PA', '15146', 'http://www.monroeville.pa.us'),
    ('Municipal Manager', 'Municipality of Monroeville', '2700 Monroeville Blvd', '', 'Monroeville', 'PA', '15146', 'http://www.monroeville.pa.us'),
    ('Montgomery Borough', '35 South Main Street', '', '', 'Montgomery', 'PA', '17752', 'http://www.montgomeryborough.org'),
    ('PATRICIA GOODLIN', '495 HILEMAN ROAD', '', '', 'CHERRY TREE', 'PA', '15724', ''),
    ('Patricia Goodlin', '495 Hileman Road', '', '', 'Cherry Tree', 'PA', '15724', ''),
    ('Nicole Dixon', '1360 Old Turnpike Road', 'PO Box 28', '', 'Allport', 'PA', '16821', ''),
    ('Nicole Dixon', '1360 Old Turnpike Road', 'P.O. Box 28', '', 'Allport', 'PA', '16821', ''),
    ('Mount Union Borough', '9 West Market Street', '', '', 'Mount Union', 'PA', '17066', ''),
    ('Linda Yeich', '401 N. Second Street', '', '', 'Pottsville', 'PA', '17901', ''),
    ('Donegal School District - Sandee Rinard', '1051 Koser Road', '', '', 'Mount Joy', 'PA', '17552', 'http://www.donegal.k12.pa.us'),
    ('Cari Buck', '575 Route 442 Hwy.', '', '', 'Muncy', 'PA', '17756', ''),
    ('Ann Smith', '409 Yetter Road', '', '', 'Pennsdale', 'PA', '17756', ''),
    ('Legal Tax Service', '714 Lebanon Rd.', '', '', 'West Mifflin', 'PA', '15122', 'http://www.legaltaxservice.com'),
    ('Legal Tax Service', '714 Lebanon Rd', '', '', 'West Mifflin', 'PA', '15122', ''),
    ('JUDITH SHERWOOD', '1015 FIRST STREET', 'SUITE 3', '', 'NANTY GLO', 'PA', '15943', ''),
    ('Philip K. Fuller', '196 Ligonier St.', 'PO Box 180', '', 'New Florence', 'PA', '15944', ''),
    ('Samantha Sharpless', '233 Miller Road', '', '', 'Rochester', 'PA', '15074', 'http://www.newsewickley.com'),
    ('Samantha Sharpless', '233 Miller Rd.', '', '', 'Rochester', 'PA', '15074', ''),
    ('Donna Little', '33 Wilderness Lane', '', '', 'Mahaffey', 'PA', '15767', ''),
    ('Jennifer Brothers', '2893 Town Road', '', '', 'Mahaffey', 'PA', '15757', ''),
    ('Sarah Snyder', '404 F.A. Cassin Jr. Avenue', 'PO Box 167', '', 'Newell', 'PA', '15466', ''),
    ('SARAH SNYDER', 'P.O. BOX 167', '', '', 'NEWELL', 'PA', '15466', ''),
    ('Newton Township Tax Collector', '1528 Newton Ransom Blvd.', '', '', 'Clarks Summit', 'PA', '18411', 'http://www.newton-township.com'),
    ('Francine Norton', 'Newtown Township', '1528 Newton-Ransom Blvd', '', 'CLARKS SUMMIT', 'PA', '18411', ''),
    ('Thomas Falcioni', '400 North Branch Road', '', '', 'Oakdale', 'PA', '15071', 'https://www.northfayettepa.gov/'),
    ('Tom Falcioni', 'PO Box 239', '', '', 'Oakdale', 'PA', '15071', ''),
    ('Ruth Rohrer', '1738 Newport Avenue', '', '', 'Northampton', 'PA', '18067', ''),
    ('J.P. Harris Associate LLC', 'P.O. Box 226', '', '', 'Mechanicsburg', 'PA', '17055', ''),
    ('Northumberland Borough', '175 Orange Street', '', '', 'Northumberland', 'PA', '17857', 'http://www.norrypa.us'),
    ('Natalie Sullivan', '1719 Roosevelt Rd', '', '', 'Pittsburgh', 'PA', '15237', 'http://www.ohiotwp.org'),
    ('Ohio Township', '1719 Roosevelt Road', '', '', 'Pittsburgh', 'PA', '15237', ''),
    ('Old Lycoming Township', '1951 Green Avenue', '', '', 'Williamsport', 'PA', '17701', ''),
    ('Cindi McGarvey', 'PO Box 363', '', '', 'Orbisonia', 'PA', '17243', ''),
    ('Linda K Strauser', 'PO Box 244', '', '', 'Parker', 'PA', '16049', ''),
    ('Amy Perroz', '1129 Industrial Park Rd, Box 11, Ste 210', '', '', 'Vandergrift', 'PA', '15690', ''),
    ('SUZANNE DREISTADT', '600 N RAILROAD ST', '', '', 'PENN', 'PA', '15675', ''),
    ('Suzanne Dreistadt', '600 N. Railroad Street', '', '', 'Penn', 'PA', '15675', ''),
    ('Ed Sheehy', '2001 Municipal Court', '', '', 'Harrison City', 'PA', '15636-0456', ''),
    ('Ed Sheehy', 'Municipal Building', '', '', 'Harrison City', 'PA', '15636', ''),
    ('Rebecca D. Johnson', '1 Township Dr.', 'PO Box 363', '', 'Star Junction', 'PA', '15482', ''),
    ('Gina Dreucci', 'P. O. Box 653', '400 Liberty Street', '', 'Perryopolis', 'PA', '15473', ''),
    ('Gina E Dreucci', '400 Liberty Street, SuiteB', 'P.O. Box 653', '', 'Perryopolis', 'PA', '15473', ''),
    ('Wendy Dunmire', 'PO Box 83', '472 King Street', '', 'Petersburg', 'PA', '16669-0099', ''),
    ('CITY OF PHILADELPHIA', 'DEPARTMENT OF REVENUE', 'ROOM 630, MUN. SERVICES BUILDING', '', 'PHILADELPHIA', 'PA', '19107', 'www.phila.gov/revenue'),
    ('PINE CREEK TOWNSHIP', 'PO BOX 596', '', '', 'AVIS', 'PA', '17721', ''),
    ('Berkheimer Tax Administrator', '50 North 7th St.', '', '', 'Bangor', 'PA', '18013', ''),
    ('DOROTHY GAGEN', '13969 LEWIS AVE', '', '', 'LINESVILLE', 'PA', '16424', ''),
    ('Monroeville Tax Office', 'Municipality of Monroeville', '2700 Monroeville Blvd', '', 'Monroeville', 'PA', '15146-2388', 'http://www.monroeville.pa.us'),
    ('TREASURER, CITY OF PITTSBURGH', '414 GRANT STREET', '', '', 'PITTSBURGH', 'PA', '15219-2476', 'http://pittsburghpa.gov'),
    ('Berkheimer-Seneca Valley', '305 E Grandview Ave', '', '', 'Zelienople', 'PA', '16063', 'http://www.hab-inc.com'),
    ('BERKHEIMERS ASSOCIATES', '15 PUBLIC SQUARE', 'SUITE 500', '', 'WILKES-BARRE', 'PA', '18701', ''),
    ('Leonard Bartosiewicz', '1795 West Mountain Road', '', '', 'Plymouth', 'PA', '18651', ''),
    ('Carlene J Bowers', '24 Pine Creek Avenue', '', '', 'Jersey Shore', 'PA', '17740', ''),
    ('Grace Coffman', '5848 Wyndhill Lane', '', '', 'Huntingdon', 'PA', '16652', ''),
    ('Tonya Milton', '590 Spruce Alley', 'PO Box 82', '', 'Punxsutawney', 'PA', '15767', 'http://www.punxsutawneyboro.com'),
    ('Gwen Smith', '13586 State Hwy 198', '', '', 'Guys Mills', 'PA', '16327', ''),
    ('JANNIE L SHIREY', 'GRASS FLAT RD P.O. BOX 201', '', '', 'PARKER', 'PA', '16049', ''),
    ('Tri-State Financial Group', '408 East Fourth Street, Suite 207', 'PO Box 38', '', 'Bridgeport', 'PA', '19405', 'http://tfgtax.com'),
    ('Borough of Riverside', '415 Dewart Street', 'P O Box 307', '', 'Riverside', 'PA', '17868-0307', 'http://WWW.RiversideBorough.Org'),
    ('Roaring Spring Borough-Lisa A Peel', '616 Spang Street', 'P.O. Box 33', '', 'Roaring Spring', 'PA', '16673', 'http://www.roaringspring.net'),
    ('Roaring Spring Borough', 'PO Box 33', '', '', 'Roaring Spring', 'PA', '16673', ''),
    ('Alisha Kendall', '1055 Valley View Road', '', '', 'Bulger', 'PA', '15019', ''),
    ('Rochester Township', '1013 Elm Street', '', '', 'Rochester', 'PA', '15074', ''),
    ('Rockhill Borough', 'PO Box 275', '487 Meadow Street', '', 'Rockhill Furnace', 'PA', '17249', ''),
    ('LINDSAY SCRIP', 'P. O. BOX 84', '', '', 'ROSCOE', 'PA', '15477', ''),
    ('Joseph B Dengel', '64 Main Street', 'P.O. Box 317', '', 'Rouseville', 'PA', '16344-0317', ''),
    ('Karen Magnone', '861 Mount Jackson Road', '', '', 'New Castle', 'PA', '16102', ''),
    ('Saegertown Borough', '603 Erie Street', 'Po Box 558', '', 'Saegertown', 'PA', '16433-0558', 'http://www.saegertownpa.com'),
    ('BECKY MARUCA', 'PO BOX 180', '', '', 'Slickville', 'PA', '15684', ''),
    ('Kimberly Luther', 'P.O Box 45', '', '', 'Cresson', 'PA', '16630', ''),
    ('Kimberly M. Luther', 'Sankertown Borough', 'P.O. Box 45', '', 'Cresson', 'PA', '16630-0045', ''),
    ('Kristen Savanick', '223 Pittsburgh Street', '', '', 'Scottdale', 'PA', '15683', ''),
    ('Cathy Nealon Wechsler', 'Single Tax Office', '315 Franklin Ave', '', 'Scranton', 'PA', '18503', 'http://www.scrantontaxoffice.org'),
    ('Christie L Torquato', 'PO Box 169', '', '', 'Cairnbrook', 'PA', '15924', ''),
    ('Christie Torquato', 'P.O. Box 169', '', '', 'Cairnbrook', 'PA', '15924', ''),
    ('LaDawn Leitzel', '42 W 8th Ave', 'PO Box 273', '', 'Shamokin Dam', 'PA', '17876-0273', 'http://www.shamokindam.net'),
    ('Shippingport Borough', 'PO Box 76', '', '', 'Shippingport', 'PA', '15077', ''),
    ('Bethany Shoemaker', '15480 Croghan Pike', '', '', 'Shirleysburg', 'PA', '17066', ''),
    ('Michael Sample', '278 S. Marvin Street', '', '', 'Smethport', 'PA', '16749', ''),
    ('Laura Smith', '92 Highland St', '', '', 'Smicksburg', 'PA', '16256', ''),
    ('AMY J YADRICK', 'PO BOX 392', '1 BISCAYNE DRIVE', '', 'SLOVAN', 'PA', '15078', ''),
    ('Paula J Herzog', '467 St Tikhons Rd', '', '', 'Waymart', 'PA', '18472', ''),
    ('ELIZABETH H. GILES', '1503 S Pittsburgh Street', '', '', 'South Connellsville', 'PA', '15425', ''),
    ('Carri Mathieson', '507 Maple Street', 'PO Box 121', '', 'South Fork', 'PA', '15956', ''),
    ('Keystone Collections Group', '546 Wendel road', '', '', 'Irwin', 'PA', '15642', 'http://www.keystonecollects.com'),
    ('TOWNSHIP OF SOUTH PARK', '2675 BROWNSVILLE ROAD', '', '', 'SOUTH PARK', 'PA', '15129', 'http://www.southparktwp.com'),
    ('Dottie White Mertz', '2651 Euclid Avenue', '', '', 'Duboistown', 'PA', '17702', 'http://www.southwilliamsport.net'),
    ('Corry H Sheffler', '424 Brandon Street', '', '', 'Greensburg', 'PA', '15601', 'http://www.swgreensburg.org'),
    ('Berkheimer', '50 North 7th Street', '', '', 'Bangor', 'PA', '18013', ''),
    ('Jacqueline Galiffa', '261 Grandview Way', '', '', 'Charleroi', 'PA', '15022', ''),
    ('Deborah Browne', 'P.O. Box 106', '795 Center Avenue', '', 'Beaver Springs', 'PA', '17812', ''),
    ('Anne Marie Pellegrino', '50 Powell Rd', '', '', 'Springfield', 'PA', '19064-2446', 'http://www.springfielddelco.org'),
    ('Berkheimer', '3608 West 2th Street', 'Suite 202', '', 'Erie', 'PA', '16506', ''),
    ('Lisa J Martina', '225 Market Street', '', '', 'Sunbury', 'PA', '17801', 'http://www.sunburypa.org'),
    ('J.P. Harris', 'P.O. Box 226', '101 Rich Valley Rd', '', 'Mechanicsburg', 'PA', '17050', ''),
    ('Joann B Hancock', 'PO Box 219', '', '', 'White Mills', 'PA', '18473', ''),
    ('Joann B Hancock', 'PO BOX 219', '', '', 'White Mills', 'PA', '18473', ''),
    ('Dorothy McLaughlin', '874 Hex Highway', '', '', 'Hamburg', 'PA', '19526', ''),
    ('Tredyffin Township', '1100 Duportail Road', '', '', 'Berwyn', 'PA', '19312', ''),
    ('Esther Lelinski', '500 Main St', '', '', 'Tulllytown', 'PA', '19007', 'http://www.tullytownborough.com'),
    ('J P Harris Associates, LLC', 'P. O. Box 226', '', '', 'Mechanicsburg', 'PA', '17055', 'http://jpharrisassociates.com'),
    ('J P Harris Associates LLC', 'P. O. Box 226', '', '', 'Mechanicsburg', 'PA', '17055', 'http://jpharrisassociates.com'),
    ('Camilla Zimmerman', '40 Cherry Tree Lane', '', '', 'Turbotville', 'PA', '17772', ''),
    ('Brenda Bianchi', 'BOROUGH OF TURTLE CREEK', '125 MONROEVILLE AVENUE', '', 'TURTLE CREEK', 'PA', '15145', ''),
    ('ALTOONA AREA SCHOOL DISTRICT', 'Tax Office', 'P.O.BOX 1967', '', 'Altoona', 'PA', '16603', ''),
    ('York Adams Tax Bureau - Gettysburg Office', '240 West St', '', '', 'Gettysburg', 'PA', '17325-4374', 'http://www.yatb.com'),
    ('Matt Burkhardt', '152 Beatty-County Rd', '', '', 'Latrobe', 'PA', '15650', ''),
    ('MATT BURKARDT', '152 BEATTY COUNTY ROAD', '', '', 'LATROBE', 'PA', '15650', ''),
    ('Michael J. Ciach', 'Borough of Upland', '224 Castle Avenue', '', 'UPLAND', 'PA', '19015', 'http://www.uplandboro.org'),
    ('Cristina Longwill', '3920 - 7th Street Road', '', '', 'New Kensington', 'PA', '15068', ''),
    ('Cristina Longwill', '3920 7th Street Road', '', '', 'New Kensington', 'PA', '15068', ''),
    ('ECollect', '804 Fayette Street', '', '', 'Conshohocken', 'PA', '19428', 'https://www.ecollectplus.com'),
    ('Tri-State Financial Group LLC', 'ACT 511 Tax Collector', 'PO Box 38', '408 East Fourth ST Suite 106', 'Bridgeport', 'PA', '19405', 'http://www.tfgtax.com'),
    ('Upper Merion Twp Act 511 Tax Collector', '175 Valley Forge Rd', '', '', 'King of Prussia', 'PA', '19406', ''),
    ('Brenda Cottom', '604 Stauffer Street', '', '', 'Scottdale', 'PA', '15683', ''),
    ('cindy holdren', '26 viginia lane', '', '', 'Danville', 'PA', '17821', ''),
    ('Arlene Klick', '125 WASHINGTON AVENUE', '', '', 'VANDERGRIFT', 'PA', '15690', ''),
    ('Mary Ann Risboskin', '433 Clinton Street', '', '', 'Vandling', 'PA', '18421', 'http://www.vandlingpa.us'),
    ('Berkheimer Associates', 'HAB-EIT', 'PO Box 25132', '', 'Lehigh Valley', 'PA', '18002', 'http://www.hab-inc.com'),
    ('Nicole Ennis', 'PO Box 121', 'Wallaceton PA 16876', '', 'Wallaceton', 'PA', '16876', ''),
    ('Washington Township', '357 Adrian Sherrett Road', '', '', 'Adrian', 'PA', '16210', 'http://www.WashingtonTwpACPA.gov'),
    ('Joan Jones', '7951 Center Street', '', '', 'Emerald', 'PA', '18080', ''),
    ('Washington Twp EIT Tax Collector', '7951 Center Street', '', '', 'Emerald', 'PA', '18080', ''),
    ('J P Harris and Associates', 'P O Box 226', '', '', 'Mechanisburg,', 'PA', '17055', ''),
    ('Borough of Watsontown', '318 Main St', 'PO Box 273', '', 'Watsontown', 'PA', '17777', 'http://watsontownpa.info'),
    ('Michelle A. Gogolski', 'PO Box 280', '', '', 'Waymart', 'PA', '18472', ''),
    ('Jeri Goodbrod', 'P. O. BOX 554', '', '', 'MCELHATTAN', 'PA', '17748', ''),
    ('Tax Collector', 'PO BOX 554', '', '', 'MCELHATTAN', 'PA', '17748', ''),
    ('Mary Ellen Reed', '1653 Ferguson Valley Road', '', '', 'McVeytown', 'PA', '17051', ''),
    ('West Bethlehem Township', 'PO Box 309', '247 Jefferson Ave Suite 2', '', 'Marianna', 'PA', '15345', 'http://www.westbethlehemtwp.com'),
    ('Tri-State Financial Services', '408 E 4th St #207', '', '', 'Bridgeport', 'PA', '19405', ''),
    ('Wilson Area School District', '2040 Washington Blvd', '', '', 'Easton', 'PA', '18042', ''),
    ('WEST LEBANON TOWNSHIP', '322 NORTH 22ND STREET', '', '', 'LEBANON', 'PA', '17046', ''),
    ('Julie Clouse', '2017 Church Street', '', '', 'Lebanon', 'PA', '17046', ''),
    ('H. Kevin Smith', '131 Woodland Drive', '', '', 'West Leechburg', 'PA', '15656', ''),
    ('Kevin Smith', '131 Woodland Drive', '', '', 'West Leechburg', 'PA', '15656', ''),
    ('Legal Tax Service', '714 Lebanon Road', '', '', 'West Mifflin', 'PA', '15122', 'http://legaltaxservice.com/'),
    ('Sabrina Lunetto', '735R Cooper Avenue', '', '', 'Johnstown', 'PA', '15906', ''),
    ('Courtney Rykala', 'WESTMONT BOROUGH', '1000 LUZERNE STREET', '', 'JOHNSTOWN', 'PA', '15905', 'http://westmontborough.com'),
    ('DAVID H. MYERS', '709 WEST SECOND STREET', '', '', 'WILLIAMSBURG', 'PA', '16693', ''),
    ('Berkheimer Tax Administrator', '3608 W 26th Street Suite 202', '', '', 'Erie', 'PA', '16506', 'http://www.hab-inc.com'),
    ('Wilson Borough', '2040 Hay Terrace', '', '', 'Easton', 'PA', '18042', 'http://www.wilsonborough.org'),
    ('WOLF TOWNSHIP', '695 ROUTE 405 HIGHWAY', '', '', 'HUGHESVILLE', 'PA', '17737', 'http://www.wolftownship.org'),
    ('ELEANOR HARCLERODE', '6385 CLOVER CREEK RD.', '', '', 'WILLIAMSBURG', 'PA', '16693', ''),
    ('Janine Sarnese', 'P.O. Box 638', '', '', 'Youngstown', 'PA', '15696', ''),
    ('JANINE SARNESE', '2026 ATLANTIS DRIVE', 'PO BOX 638', '', 'YOUNGSTOWN', 'PA', '15696', ''),
)
# fmt: on

ROWS = """\
010101	ADAMS	EAST BERLIN BORO	BERMUDIAN SPRINGS S D	1	0.5	1.2	0	0	52	0	12000	0	1	83		ADAMS TAX COLLECTION DISTRICT
010102	ADAMS	HAMILTON TWP	BERMUDIAN SPRINGS S D	1	0.5	1.2	0	0	52	0	12000	0	1	83		ADAMS TAX COLLECTION DISTRICT
010103	ADAMS	HUNTINGTON TWP	BERMUDIAN SPRINGS S D	1	0.5	1.2	0	0	0	0	0	0	1			ADAMS TAX COLLECTION DISTRICT
010104	ADAMS	LATIMORE TWP	BERMUDIAN SPRINGS S D	0	0.5	1.2	0	0	0	0	0	0	1			ADAMS TAX COLLECTION DISTRICT
010105	ADAMS	READING TWP	BERMUDIAN SPRINGS S D	1	0.5	1.2	0	0	0	0	0	0	1			ADAMS TAX COLLECTION DISTRICT
010106	ADAMS	YORK SPRINGS BORO	BERMUDIAN SPRINGS S D	1	0.5	1.2	0	0	0	0	0	0	1			ADAMS TAX COLLECTION DISTRICT
010201	ADAMS	ABBOTTSTOWN BORO	CONEWAGO VALLEY S D	1	0.5	1	0	0	47	5	12000	0	1	1	1	ADAMS TAX COLLECTION DISTRICT
010202	ADAMS	BERWICK TWP	CONEWAGO VALLEY S D	1	0.5	1	0	0	5	5	0	0	1	1	1	ADAMS TAX COLLECTION DISTRICT
010203	ADAMS	BONNEAUVILLE BORO	CONEWAGO VALLEY S D	1	0.5	1	0	0	5	5	0	0	1	34	1	ADAMS TAX COLLECTION DISTRICT
010204	ADAMS	CONEWAGO TWP	CONEWAGO VALLEY S D	1	0.5	1	0	0	47	5	12000	0	1	61	1	ADAMS TAX COLLECTION DISTRICT
010205	ADAMS	HAMILTON TWP	CONEWAGO VALLEY S D	1	0.5	1	0	0	47	5	12000	0	1	83	1	ADAMS TAX COLLECTION DISTRICT
010206	ADAMS	MCSHERRYSTOWN BORO	CONEWAGO VALLEY S D	1	0.5	1	0	0	47	5	12000	0	1	1	1	ADAMS TAX COLLECTION DISTRICT
010207	ADAMS	MT PLEASANT TWP	CONEWAGO VALLEY S D	1	0.5	1	0	0	0	10	0	0	1		1	ADAMS TAX COLLECTION DISTRICT
010208	ADAMS	NEW OXFORD BORO	CONEWAGO VALLEY S D	1	0.5	1	0	0	47	5	12000	0	1	1	1	ADAMS TAX COLLECTION DISTRICT
010209	ADAMS	OXFORD TWP	CONEWAGO VALLEY S D	1	0.5	1	0	0	47	5	12000	0	1	1	1	ADAMS TAX COLLECTION DISTRICT
010210	ADAMS	STRABAN TWP	CONEWAGO VALLEY S D	1	0.5	1	0	0	5	5	0	0	1	1	1	ADAMS TAX COLLECTION DISTRICT
010211	ADAMS	TYRONE TWP	CONEWAGO VALLEY S D	1	0.5	1	0	0	47	5	12000	0	1	1	1	ADAMS TAX COLLECTION DISTRICT
010301	ADAMS	CARROLL VALLEY BORO	FAIRFIELD AREA S D	0.5	0.5	1	0	0	0	0	0	0	1			ADAMS TAX COLLECTION DISTRICT
010302	ADAMS	FAIRFIELD BORO	FAIRFIELD AREA S D	1	0.5	1	0	0	10	0	0	0	1	1		ADAMS TAX COLLECTION DISTRICT
010303	ADAMS	HAMILTONBAN TWP	FAIRFIELD AREA S D	1	0.5	1	0	0	0	0	0	0	1			ADAMS TAX COLLECTION DISTRICT
010304	ADAMS	LIBERTY TWP	FAIRFIELD AREA S D	1	0.5	1	0	0	0	0	0	0	1			ADAMS TAX COLLECTION DISTRICT
010401	ADAMS	CUMBERLAND TWP	GETTYSBURG AREA S D	1	0.5	1.2	0	0	47	5	12000	0	1	1	14	ADAMS TAX COLLECTION DISTRICT
010402	ADAMS	FRANKLIN TWP	GETTYSBURG AREA S D	1	0.5	1.2	0	0	5	5	0	0	1	83	34	ADAMS TAX COLLECTION DISTRICT
010403	ADAMS	FREEDOM TWP	GETTYSBURG AREA S D	1	0.5	1.2	0	0	0	10	0	0	1		34	ADAMS TAX COLLECTION DISTRICT
010404	ADAMS	GETTYSBURG BORO	GETTYSBURG AREA S D	1	0.5	1.2	0	0	47	5	12000	0	1	1	34	ADAMS TAX COLLECTION DISTRICT
010405	ADAMS	HIGHLAND TWP	GETTYSBURG AREA S D	0.5	0.5	1.2	12000	0	0	10	0	0	1		34	ADAMS TAX COLLECTION DISTRICT
010406	ADAMS	MT JOY TWP	GETTYSBURG AREA S D	1	0.5	1.2	0	0	47	5	12000	0	1	1	34	ADAMS TAX COLLECTION DISTRICT
010407	ADAMS	STRABAN TWP	GETTYSBURG AREA S D	1	0.5	1.2	0	0	5	5	0	0	1	1	34	ADAMS TAX COLLECTION DISTRICT
010501	ADAMS	BONNEAUVILLE BORO	LITTLESTOWN AREA S D	1	0.5	1.1	0	0	5	5	0	0	1	34	1	ADAMS TAX COLLECTION DISTRICT
010502	ADAMS	GERMANY TWP	LITTLESTOWN AREA S D	1	0.5	1.1	0	0	5	5	0	0	1	1	1	ADAMS TAX COLLECTION DISTRICT
010503	ADAMS	LITTLESTOWN BORO	LITTLESTOWN AREA S D	1	0.5	1.1	0	0	47	5	12000	0	1	1	1	ADAMS TAX COLLECTION DISTRICT
010504	ADAMS	MT JOY TWP	LITTLESTOWN AREA S D	1	0.5	1.1	0	0	47	5	12000	0	1	1	1	ADAMS TAX COLLECTION DISTRICT
010505	ADAMS	MT PLEASANT TWP	LITTLESTOWN AREA S D	1	0.5	1.1	0	0	0	10	0	0	1		1	ADAMS TAX COLLECTION DISTRICT
010506	ADAMS	UNION TWP	LITTLESTOWN AREA S D	1	0.5	1.1	0	0	0	10	0	0	1		1	ADAMS TAX COLLECTION DISTRICT
010601	ADAMS	ARENDTSVILLE BORO	UPPER ADAMS S D	1	0.5	1.1	0	0	0	10	0	0	1		14	ADAMS TAX COLLECTION DISTRICT
010602	ADAMS	BENDERSVILLE BORO	UPPER ADAMS S D	1	0.5	1.1	0	0	0	10	0	0	1		14	ADAMS TAX COLLECTION DISTRICT
010603	ADAMS	BIGLERVILLE BORO	UPPER ADAMS S D	1	0.5	1.1	0	0	0	10	0	0	1		14	ADAMS TAX COLLECTION DISTRICT
010604	ADAMS	BUTLER TWP	UPPER ADAMS S D	1	0.5	1.1	0	0	0	10	0	0	1		14	ADAMS TAX COLLECTION DISTRICT
010605	ADAMS	MENALLEN TWP	UPPER ADAMS S D	1	0.5	1.1	0	0	0	10	0	0	1		14	ADAMS TAX COLLECTION DISTRICT
010606	ADAMS	TYRONE TWP	UPPER ADAMS S D	1	0.5	1.1	0	0	47	5	12000	0	1	1	299	ADAMS TAX COLLECTION DISTRICT
030101	ARMSTRONG	APOLLO BORO	APOLLO-RIDGE S D	0	0.5	0.5	0	0	5	5	0	0	0	0	0	ARMSTRONG TAX COLLECTION DISTRICT
030102	ARMSTRONG	KISKIMINETAS TWP	APOLLO-RIDGE S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	ARMSTRONG TAX COLLECTION DISTRICT
030103	ARMSTRONG	NORTH APOLLO BORO	APOLLO-RIDGE S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	ARMSTRONG TAX COLLECTION DISTRICT
030104	INDIANA	YOUNG TWP	APOLLO-RIDGE S D	0.5	0.5	0.5	0	0	42	10	12000	0	0	0	0	ARMSTRONG TAX COLLECTION DISTRICT
030105	INDIANA	BLACK LICK TWP	APOLLO-RIDGE S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	ARMSTRONG TAX COLLECTION DISTRICT
030201	ARMSTRONG	APPLEWOLD BORO	ARMSTRONG S D	1	0.5	0.5	0	0	0	0	0	0	0			ARMSTRONG TAX COLLECTION DISTRICT
030202	ARMSTRONG	ATWOOD BORO	ARMSTRONG S D	1	0.5	0.5	0	0	0	0	0	0	0			ARMSTRONG TAX COLLECTION DISTRICT
030203	ARMSTRONG	BETHEL TWP	ARMSTRONG S D	1	0.5	0.5	0	0	10	0	0	0	0	0		ARMSTRONG TAX COLLECTION DISTRICT
030204	ARMSTRONG	BOGGS TWP	ARMSTRONG S D	0	0.5	0.5	0	0	0	0	0	0	0			ARMSTRONG TAX COLLECTION DISTRICT
030205	ARMSTRONG	BURRELL TWP	ARMSTRONG S D	0	0.5	0.5	0	0	0	0	0	0	0			ARMSTRONG TAX COLLECTION DISTRICT
030206	ARMSTRONG	CADOGAN TWP	ARMSTRONG S D	1	0.5	0.5	0	0	10	0	0	0	0	0		ARMSTRONG TAX COLLECTION DISTRICT
030207	ARMSTRONG	COWANSHANNOCK TWP	ARMSTRONG S D	1	0.5	0.5	0	0	0	0	0	0	0			ARMSTRONG TAX COLLECTION DISTRICT
030208	ARMSTRONG	DAYTON BORO	ARMSTRONG S D	1	0.5	0.5	0	0	0	0	0	0	0			ARMSTRONG TAX COLLECTION DISTRICT
030209	ARMSTRONG	EAST FRANKLIN TWP	ARMSTRONG S D	0.5	0.5	0.5	0	0	52	0	12000	0	0	85		ARMSTRONG TAX COLLECTION DISTRICT
030210	ARMSTRONG	ELDERTON BORO	ARMSTRONG S D	1	0.5	0.5	0	0	10	0	2000	0	0	98		ARMSTRONG TAX COLLECTION DISTRICT
030211	ARMSTRONG	FORD CITY BORO	ARMSTRONG S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		ARMSTRONG TAX COLLECTION DISTRICT
030212	ARMSTRONG	FORD CLIFF BORO	ARMSTRONG S D	1	0.5	0.5	0	0	0	0	0	0	0			ARMSTRONG TAX COLLECTION DISTRICT
030213	ARMSTRONG	KITTANNING BORO	ARMSTRONG S D	0.5	0.5	0.5	0	0	52	0	12000	0	0	0		ARMSTRONG TAX COLLECTION DISTRICT
030214	ARMSTRONG	KITTANNING TWP	ARMSTRONG S D	1	0.5	0.5	0	0	0	0	0	0	0			ARMSTRONG TAX COLLECTION DISTRICT
030215	ARMSTRONG	MANOR TWP	ARMSTRONG S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		ARMSTRONG TAX COLLECTION DISTRICT
030216	ARMSTRONG	MANORVILLE BORO	ARMSTRONG S D	1	0.5	0.5	0	0	0	0	0	0	0			ARMSTRONG TAX COLLECTION DISTRICT
030217	ARMSTRONG	NORTH BUFFALO TWP	ARMSTRONG S D	1	0.5	0.5	0	0	0	0	0	0	0			ARMSTRONG TAX COLLECTION DISTRICT
030218	ARMSTRONG	PINE TWP	ARMSTRONG S D	1	0.5	0.5	0	0	0	0	0	0	0			ARMSTRONG TAX COLLECTION DISTRICT
030219	ARMSTRONG	PLUMCREEK TWP	ARMSTRONG S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		ARMSTRONG TAX COLLECTION DISTRICT
030220	ARMSTRONG	RAYBURN TWP	ARMSTRONG S D	0	0.5	0.5	0	0	52	0	12000	0	0	0		ARMSTRONG TAX COLLECTION DISTRICT
030221	ARMSTRONG	RURAL VALLEY BORO	ARMSTRONG S D	0	0.5	0.5	0	0	0	0	0	0	0			ARMSTRONG TAX COLLECTION DISTRICT
030222	ARMSTRONG	SOUTH BEND TWP	ARMSTRONG S D	0.5	0.5	0.5	0	0	0	0	0	0	0			ARMSTRONG TAX COLLECTION DISTRICT
030223	ARMSTRONG	VALLEY TWP	ARMSTRONG S D	0	0.5	0.5	0	0	0	0	0	0	0			ARMSTRONG TAX COLLECTION DISTRICT
030224	ARMSTRONG	WASHINGTON TWP	ARMSTRONG S D	1	0.5	0.5	0	0	10	0	0	0	0	314		ARMSTRONG TAX COLLECTION DISTRICT
030225	ARMSTRONG	WAYNE TWP	ARMSTRONG S D	0	0.5	0.5	0	0	0	0	0	0	0			ARMSTRONG TAX COLLECTION DISTRICT
030226	ARMSTRONG	WEST FRANKLIN TWP	ARMSTRONG S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		ARMSTRONG TAX COLLECTION DISTRICT
030227	ARMSTRONG	WEST KITTANNING BORO	ARMSTRONG S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		ARMSTRONG TAX COLLECTION DISTRICT
030228	ARMSTRONG	WORTHINGTON BORO	ARMSTRONG S D	0.5	0.5	0.5	0	0	52	0	12000	0	0	0		ARMSTRONG TAX COLLECTION DISTRICT
030229	INDIANA	SMICKSBURG BORO	ARMSTRONG S D	1	0.5	0.5	0	0	10	0	0	0	0	273		ARMSTRONG TAX COLLECTION DISTRICT
030230	INDIANA	WEST MAHONING TWP	ARMSTRONG S D	0.5	0.5	0.5	0	0	0	0	0	0	0			ARMSTRONG TAX COLLECTION DISTRICT
030301	ARMSTRONG	GILPIN TWP	LEECHBURG AREA S D	0	0.5	0.5	0	0	5	5	0	0	0	122	122	ARMSTRONG TAX COLLECTION DISTRICT
030302	ARMSTRONG	LEECHBURG BORO	LEECHBURG AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	ARMSTRONG TAX COLLECTION DISTRICT
030303	WESTMORELAND	WEST LEECHBURG BORO	LEECHBURG AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	328	329	ARMSTRONG TAX COLLECTION DISTRICT
040101	BEAVER	ALIQUIPPA CITY	ALIQUIPPA S D	1.2	0.7	0.5	0	0	47	5	12000	0	0	0	0	BEAVER TAX COLLECTION DISTRICT
040201	BEAVER	AMBRIDGE BORO	AMBRIDGE AREA S D	1	0.5	0.5	0	0	47	5	12000	1200	0	0	0	BEAVER TAX COLLECTION DISTRICT
040202	BEAVER	BADEN BORO	AMBRIDGE AREA S D	0.5	0.5	0.5	0	0	47	5	12000	1200	0	21	22	BEAVER TAX COLLECTION DISTRICT
040203	BEAVER	ECONOMY BORO	AMBRIDGE AREA S D	0.5	0.5	0.5	0	0	47	5	12000	1200	0	0	0	BEAVER TAX COLLECTION DISTRICT
040204	BEAVER	HARMONY TWP	AMBRIDGE AREA S D	1	0.5	0.5	0	0	47	5	12000	1200	0	2	2	BEAVER TAX COLLECTION DISTRICT
040205	BEAVER	SOUTH HEIGHTS BORO	AMBRIDGE AREA S D	0	0.5	0.5	0	0	47	5	12000	1200	0	0	2	BEAVER TAX COLLECTION DISTRICT
040301	BEAVER	BEAVER BORO	BEAVER AREA S D	0.5	0.5	0.5	0	0	47	5	12000	12000	0	0	0	BEAVER TAX COLLECTION DISTRICT
040302	BEAVER	BRIDGEWATER BORO	BEAVER AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	BEAVER TAX COLLECTION DISTRICT
040303	BEAVER	BRIGHTON TWP	BEAVER AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	BEAVER TAX COLLECTION DISTRICT
040304	BEAVER	VANPORT TWP	BEAVER AREA S D	0.5	0.5	0.5	0	0	47	5	12000	12000	0	312	0	BEAVER TAX COLLECTION DISTRICT
040401	BEAVER	BEAVER FALLS CITY	BIG BEAVER FALLS A S D	1.5	1	0.5	0	0	47	5	12000	12000	0	0	0	BEAVER TAX COLLECTION DISTRICT
040402	BEAVER	BIG BEAVER BORO	BIG BEAVER FALLS A S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	BEAVER TAX COLLECTION DISTRICT
040403	BEAVER	EASTVALE BORO	BIG BEAVER FALLS A S D	0.5	0.5	0.5	0	0	47	5	12000	12000	0	0	0	BEAVER TAX COLLECTION DISTRICT
040404	BEAVER	HOMEWOOD BORO	BIG BEAVER FALLS A S D	0.5	0.5	0.5	0	0	47	5	12000	12000	0	0	0	BEAVER TAX COLLECTION DISTRICT
040405	BEAVER	KOPPEL BORO	BIG BEAVER FALLS A S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	BEAVER TAX COLLECTION DISTRICT
040406	BEAVER	NEW GALILEE BORO	BIG BEAVER FALLS A S D	0	0.5	0.5	0	0	0	5	0	12000	0		0	BEAVER TAX COLLECTION DISTRICT
040407	BEAVER	WHITE TWP	BIG BEAVER FALLS A S D	0	0.5	0.5	0	0	5	5	0	12000	0	0	0	BEAVER TAX COLLECTION DISTRICT
040501	BEAVER	CHIPPEWA TWP	BLACKHAWK S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	BEAVER TAX COLLECTION DISTRICT
040502	BEAVER	DARLINGTON BORO	BLACKHAWK S D	0.5	0.5	0.5	0	0	5	5	0	0	0	0	0	BEAVER TAX COLLECTION DISTRICT
040503	BEAVER	DARLINGTON TWP	BLACKHAWK S D	0.5	0.5	0.5	0	0	21	5	12000	0	0	0	0	BEAVER TAX COLLECTION DISTRICT
040504	BEAVER	PATTERSON HEIGHTS BORO	BLACKHAWK S D	0.5	0.5	0.5	0	0	0	10	0	0	0		0	BEAVER TAX COLLECTION DISTRICT
040505	BEAVER	PATTERSON TWP	BLACKHAWK S D	0.5	0.5	0.5	0	0	0	10	0	0	0		0	BEAVER TAX COLLECTION DISTRICT
040506	BEAVER	SOUTH BEAVER TWP	BLACKHAWK S D	0.5	0.5	0.5	0	0	0	10	0	0	0		0	BEAVER TAX COLLECTION DISTRICT
040507	BEAVER	WEST MAYFIELD BORO	BLACKHAWK S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	BEAVER TAX COLLECTION DISTRICT
040508	LAWRENCE	ENON VALLEY BORO	BLACKHAWK S D	0.5	0.5	0.5	0	0	0	10	0	0	0		0	BEAVER TAX COLLECTION DISTRICT
040601	BEAVER	CENTER TWP	CENTRAL VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	BEAVER TAX COLLECTION DISTRICT
040602	BEAVER	MONACA BORO	CENTRAL VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	BEAVER TAX COLLECTION DISTRICT
040603	BEAVER	POTTER TWP	CENTRAL VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	BEAVER TAX COLLECTION DISTRICT
040701	BEAVER	CONWAY BORO	FREEDOM AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	BEAVER TAX COLLECTION DISTRICT
040702	BEAVER	FREEDOM BORO	FREEDOM AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	BEAVER TAX COLLECTION DISTRICT
040703	BEAVER	NEW SEWICKLEY TWP	FREEDOM AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	210	211	BEAVER TAX COLLECTION DISTRICT
040801	BEAVER	HOPEWELL TWP	HOPEWELL AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	BEAVER TAX COLLECTION DISTRICT
040802	BEAVER	INDEPENDENCE TWP	HOPEWELL AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	BEAVER TAX COLLECTION DISTRICT
040803	BEAVER	RACCOON TWP	HOPEWELL AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	BEAVER TAX COLLECTION DISTRICT
040901	BEAVER	MIDLAND BORO	MIDLAND BORO S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	BEAVER TAX COLLECTION DISTRICT
041001	BEAVER	DAUGHERTY TWP	NEW BRIGHTON AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	BEAVER TAX COLLECTION DISTRICT
041002	BEAVER	FALLSTON BORO	NEW BRIGHTON AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	BEAVER TAX COLLECTION DISTRICT
041003	BEAVER	NEW BRIGHTON BORO	NEW BRIGHTON AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	BEAVER TAX COLLECTION DISTRICT
041004	BEAVER	PULASKI TWP	NEW BRIGHTON AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	BEAVER TAX COLLECTION DISTRICT
041101	BEAVER	FRANKLIN TWP	RIVERSIDE BEAVER CO S D	0.5	0.5	0.5	0	0	52	0	12000	0	0	0		BEAVER TAX COLLECTION DISTRICT
041102	BEAVER	MARION TWP	RIVERSIDE BEAVER CO S D	0.5	0.5	0.5	0	0	52	0	12000	0	0	0		BEAVER TAX COLLECTION DISTRICT
041103	BEAVER	NORTH SEWICKLEY TWP	RIVERSIDE BEAVER CO S D	0.5	0.5	0.5	0	0	0	0	0	0	0			BEAVER TAX COLLECTION DISTRICT
041201	BEAVER	EAST ROCHESTER BORO	ROCHESTER AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	90	91	BEAVER TAX COLLECTION DISTRICT
041202	BEAVER	ROCHESTER BORO	ROCHESTER AREA S D	1	1	0.5	0	0	47	5	12000	0	0	0	0	BEAVER TAX COLLECTION DISTRICT
041203	BEAVER	ROCHESTER TWP	ROCHESTER AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	256	0	BEAVER TAX COLLECTION DISTRICT
041301	BEAVER	FRANKFORT SPRINGS BORO	SOUTH SIDE AREA S D	0	0.5	0.5	0	0	0	5	0	0	0		116	BEAVER TAX COLLECTION DISTRICT
041302	BEAVER	GEORGETOWN BORO	SOUTH SIDE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	121	116	BEAVER TAX COLLECTION DISTRICT
041303	BEAVER	GREENE TWP	SOUTH SIDE AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	116	BEAVER TAX COLLECTION DISTRICT
041304	BEAVER	HANOVER TWP	SOUTH SIDE AREA S D	1	0.5	0.5	0	0	0	5	0	0	0		116	BEAVER TAX COLLECTION DISTRICT
041305	BEAVER	HOOKSTOWN BORO	SOUTH SIDE AREA S D	0	0.5	0.5	0	0	0	5	0	0	0		116	BEAVER TAX COLLECTION DISTRICT
041306	BEAVER	SHIPPINGPORT BORO	SOUTH SIDE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	270	BEAVER TAX COLLECTION DISTRICT
041401	BEAVER	GLASGOW BORO	WESTERN BEAVER CO S D	1	0.5	0.5	0	0	0	0	0	0	0			BEAVER TAX COLLECTION DISTRICT
041402	BEAVER	INDUSTRY BORO	WESTERN BEAVER CO S D	1	0.5	0.5	0	0	52	0	12000	0	0	141		BEAVER TAX COLLECTION DISTRICT
041403	BEAVER	OHIOVILLE BORO	WESTERN BEAVER CO S D	1	0.5	0.5	0	0	0	0	0	0	0			BEAVER TAX COLLECTION DISTRICT
050101	BEDFORD	BEDFORD BORO	BEDFORD AREA S D	1	0.5	1	0	0	47	5	12000	0	2	2	2	BEDFORD TAX COLLECTION DISTRICT
050102	BEDFORD	BEDFORD TWP	BEDFORD AREA S D	1	0.5	1	0	0	42	10	12000	0	2	2	2	BEDFORD TAX COLLECTION DISTRICT
050103	BEDFORD	COLERAIN TWP	BEDFORD AREA S D	1	0.5	1	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050104	BEDFORD	CUMBERLAND VALLEY TWP	BEDFORD AREA S D	1	0.5	1	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050105	BEDFORD	HARRISON TWP	BEDFORD AREA S D	1	0.5	1	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050106	BEDFORD	HYNDMAN BORO	BEDFORD AREA S D	0.5	0.5	1	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050107	BEDFORD	LONDONDERRY TWP	BEDFORD AREA S D	1	0.5	1	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050108	BEDFORD	MANNS CHOICE BORO	BEDFORD AREA S D	1	0.5	1	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050109	BEDFORD	RAINSBURG BORO	BEDFORD AREA S D	1	0.5	1	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050110	BEDFORD	SNAKE SPRING TWP	BEDFORD AREA S D	1	0.5	1	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050201	BEDFORD	EAST ST CLAIR TWP	CHESTNUT RIDGE S D	1	0.5	0.5	0	0	0	0	0	0	2			BEDFORD TAX COLLECTION DISTRICT
050202	BEDFORD	JUNIATA TWP	CHESTNUT RIDGE S D	1	0.5	0.5	0	0	0	0	0	0	2			BEDFORD TAX COLLECTION DISTRICT
050203	BEDFORD	KING TWP	CHESTNUT RIDGE S D	1	0.5	0.5	0	0	0	0	0	0	2			BEDFORD TAX COLLECTION DISTRICT
050204	BEDFORD	LINCOLN TWP	CHESTNUT RIDGE S D	1	0.5	0.5	0	0	0	0	0	0	2			BEDFORD TAX COLLECTION DISTRICT
050205	BEDFORD	NAPIER TWP	CHESTNUT RIDGE S D	1	0.5	0.5	0	0	0	0	0	0	2			BEDFORD TAX COLLECTION DISTRICT
050206	BEDFORD	NEW PARIS BORO	CHESTNUT RIDGE S D	1	0.5	0.5	0	0	0	0	0	0	2			BEDFORD TAX COLLECTION DISTRICT
050207	BEDFORD	PAVIA TWP	CHESTNUT RIDGE S D	1	0.5	0.5	0	0	0	0	0	0	2			BEDFORD TAX COLLECTION DISTRICT
050208	BEDFORD	PLEASANTVILLE BORO	CHESTNUT RIDGE S D	1	0.5	0.5	0	0	0	0	0	0	2			BEDFORD TAX COLLECTION DISTRICT
050209	BEDFORD	SCHELLSBURG BORO	CHESTNUT RIDGE S D	0	0.5	0.5	0	0	0	0	0	0	2			BEDFORD TAX COLLECTION DISTRICT
050210	BEDFORD	ST CLAIRSVILLE BORO	CHESTNUT RIDGE S D	0	0.5	0.5	0	0	0	0	0	0	2			BEDFORD TAX COLLECTION DISTRICT
050211	BEDFORD	WEST ST CLAIR TWP	CHESTNUT RIDGE S D	1	0.5	0.5	0	0	0	0	0	0	2			BEDFORD TAX COLLECTION DISTRICT
050301	BEDFORD	EAST PROVIDENCE TWP	EVERETT AREA S D	1	0.5	1.1	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050302	BEDFORD	EVERETT BORO	EVERETT AREA S D	1	0.5	1.1	0	0	42	10	12000	0	2	2	2	BEDFORD TAX COLLECTION DISTRICT
050303	BEDFORD	MANN TWP	EVERETT AREA S D	1	0.5	1.1	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050304	BEDFORD	MONROE TWP	EVERETT AREA S D	1	0.5	1.1	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050305	BEDFORD	SOUTHAMPTON TWP	EVERETT AREA S D	1	0.5	1.1	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050306	BEDFORD	WEST PROVIDENCE TWP	EVERETT AREA S D	1	0.5	1.1	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050401	BEDFORD	BLOOMFIELD TWP	NORTHN BEDFORD CO S D	0	0.5	0.5	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050402	BEDFORD	HOPEWELL BORO	NORTHN BEDFORD CO S D	1	0.5	0.5	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050403	BEDFORD	HOPEWELL TWP	NORTHN BEDFORD CO S D	0.5	0.5	0.5	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050404	BEDFORD	SOUTH WOODBURY TWP	NORTHN BEDFORD CO S D	1	0.5	0.5	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050405	BEDFORD	WOODBURY BORO	NORTHN BEDFORD CO S D	1	0.5	0.5	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050406	BEDFORD	WOODBURY TWP	NORTHN BEDFORD CO S D	1	0.5	0.5	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050501	BEDFORD	BROAD TOP TWP	TUSSEY MOUNTAIN S D	1	0.5	0.5	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050502	BEDFORD	COALDALE BORO	TUSSEY MOUNTAIN S D	0	0.5	0.5	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050503	BEDFORD	LIBERTY TWP	TUSSEY MOUNTAIN S D	0	0.5	0.5	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050504	BEDFORD	SAXTON BORO	TUSSEY MOUNTAIN S D	1	0.5	0.5	0	0	5	5	0	0	2	2	2	BEDFORD TAX COLLECTION DISTRICT
050505	HUNTINGDON	BROAD TOP CITY BORO	TUSSEY MOUNTAIN S D	0.5	0.5	0.5	0	0	5	5	0	0	2	2	2	BEDFORD TAX COLLECTION DISTRICT
050506	HUNTINGDON	CARBON TWP	TUSSEY MOUNTAIN S D	1	0.5	0.5	0	0	5	5	0	0	2	2	2	BEDFORD TAX COLLECTION DISTRICT
050507	HUNTINGDON	COALMONT BORO	TUSSEY MOUNTAIN S D	1	0.5	0.5	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050508	HUNTINGDON	DUDLEY BORO	TUSSEY MOUNTAIN S D	0	0.5	0.5	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050509	HUNTINGDON	HOPEWELL TWP	TUSSEY MOUNTAIN S D	1	0.5	0.5	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
050510	HUNTINGDON	TODD TWP	TUSSEY MOUNTAIN S D	0	0.5	0.5	0	0	5	5	0	0	2	2	2	BEDFORD TAX COLLECTION DISTRICT
050511	HUNTINGDON	WOOD TWP	TUSSEY MOUNTAIN S D	0.5	0.5	0.5	0	0	0	10	0	0	2		2	BEDFORD TAX COLLECTION DISTRICT
060101	BERKS	LOWER ALSACE TWP	ANTIETAM S D	1	0.5	0.5	0	0	52	0	12000	0	4	4		BERKS TAX COLLECTION DISTRICT
060102	BERKS	MT PENN BORO	ANTIETAM S D	1	0.5	0.5	0	0	52	0	12000	0	4	4		BERKS TAX COLLECTION DISTRICT
060201	BERKS	BALLY BORO	BOYERTOWN AREA S D	1	0.5	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
060202	BERKS	BECHTELSVILLE BORO	BOYERTOWN AREA S D	1	0.5	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
060203	BERKS	BOYERTOWN BORO	BOYERTOWN AREA S D	1	0.5	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
060204	BERKS	COLEBROOKDALE TWP	BOYERTOWN AREA S D	1	0.5	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
060205	BERKS	DOUGLASS TWP	BOYERTOWN AREA S D	1	0.5	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
060206	BERKS	EARL TWP	BOYERTOWN AREA S D	1	0.5	0.5	0	0	5	5	0	0	4	4	4	BERKS TAX COLLECTION DISTRICT
060207	BERKS	WASHINGTON TWP	BOYERTOWN AREA S D	1	0.5	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
060208	MONTGOMERY	DOUGLASS TWP	BOYERTOWN AREA S D	1	0.5	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
060209	MONTGOMERY	NEW HANOVER TWP	BOYERTOWN AREA S D	1	0.65	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
060210	MONTGOMERY	UPPER FREDERICK TWP	BOYERTOWN AREA S D	1	0.54	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
060301	BERKS	DISTRICT TWP	BRANDYWINE HEIGHTS A S D	1	0.5	0.5	0	0	5	5	0	0	4	4	4	BERKS TAX COLLECTION DISTRICT
060302	BERKS	LONGSWAMP TWP	BRANDYWINE HEIGHTS A S D	1	0.5	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
060303	BERKS	ROCKLAND TWP	BRANDYWINE HEIGHTS A S D	1	0.5	0.5	0	0	0	10	0	0	4		4	BERKS TAX COLLECTION DISTRICT
060304	BERKS	TOPTON BORO	BRANDYWINE HEIGHTS A S D	1	0.5	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
060401	BERKS	HEIDELBERG TWP	CONRAD WEISER A S D	1	0.5	0.5	0	0	52	0	12000	0	4	4		BERKS TAX COLLECTION DISTRICT
060402	BERKS	MARION TWP	CONRAD WEISER A S D	1	0.5	0.5	0	0	0	0	0	0	4			BERKS TAX COLLECTION DISTRICT
060403	BERKS	NORTH HEIDELBERG TWP	CONRAD WEISER A S D	1	0.5	0.5	0	0	0	0	0	0	4			BERKS TAX COLLECTION DISTRICT
060404	BERKS	ROBESONIA BORO	CONRAD WEISER A S D	1	0.5	0.5	0	0	52	0	12000	0	4	4		BERKS TAX COLLECTION DISTRICT
060405	BERKS	SOUTH HEIDELBERG TWP	CONRAD WEISER A S D	1	0.5	0.5	0	0	52	0	12000	0	4	4		BERKS TAX COLLECTION DISTRICT
060406	BERKS	WERNERSVILLE BORO	CONRAD WEISER A S D	1	0.5	0.5	0	0	0	0	0	0	4			BERKS TAX COLLECTION DISTRICT
060407	BERKS	WOMELSDORF BORO	CONRAD WEISER A S D	1	0.5	0.5	0	0	52	0	12000	0	4	4		BERKS TAX COLLECTION DISTRICT
060408	LANCASTER	WEST COCALICO TWP	CONRAD WEISER A S D	0.5	0.5	0.5	0	0	0	0	0	0	4			BERKS TAX COLLECTION DISTRICT
060501	BERKS	AMITY TWP	DANIEL BOONE AREA S D	1	0.5	0.5	0	0	52	0	12000	0	4	4		BERKS TAX COLLECTION DISTRICT
060502	BERKS	BIRDSBORO BORO	DANIEL BOONE AREA S D	1	0.5	0.5	0	0	52	0	12000	0	4	4		BERKS TAX COLLECTION DISTRICT
060503	BERKS	UNION TWP	DANIEL BOONE AREA S D	1	0.5	0.5	0	0	52	0	12000	0	4	0		BERKS TAX COLLECTION DISTRICT
060601	BERKS	EXETER TWP	EXETER TOWNSHIP S D	1	0.5	0.5	0	0	42	10	12000	12000	4	4	4	BERKS TAX COLLECTION DISTRICT
060602	BERKS	ST LAWRENCE BORO	EXETER TOWNSHIP S D	1	0.5	0.5	0	0	42	10	12000	12000	4	4	4	BERKS TAX COLLECTION DISTRICT
060701	BERKS	FLEETWOOD BORO	FLEETWOOD AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	4	4	4	BERKS TAX COLLECTION DISTRICT
060702	BERKS	MAIDENCREEK TWP	FLEETWOOD AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	4	4	4	BERKS TAX COLLECTION DISTRICT
060703	BERKS	RICHMOND TWP	FLEETWOOD AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	4	4	4	BERKS TAX COLLECTION DISTRICT
060801	BERKS	BRECKNOCK TWP	GOVERNOR MIFFLIN S D	1	0.5	0.5	0	0	0	10	0	0	4		4	BERKS TAX COLLECTION DISTRICT
060802	BERKS	CUMRU TWP	GOVERNOR MIFFLIN S D	1	0.5	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
060803	BERKS	KENHORST BORO	GOVERNOR MIFFLIN S D	1	0.5	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
060804	BERKS	MOHNTON BORO	GOVERNOR MIFFLIN S D	1	0.5	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
060805	BERKS	SHILLINGTON BORO	GOVERNOR MIFFLIN S D	1	0.5	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
060901	BERKS	HAMBURG BORO	HAMBURG AREA S D	1	0.5	0.5	0	0	52	0	12000	0	4	4		BERKS TAX COLLECTION DISTRICT
060902	BERKS	PERRY TWP	HAMBURG AREA S D	1	0.5	0.5	0	0	26	0	12000	0	4	4		BERKS TAX COLLECTION DISTRICT
060903	BERKS	SHOEMAKERSVILLE BORO	HAMBURG AREA S D	1	0.5	0.5	0	0	52	0	12000	0	4	4		BERKS TAX COLLECTION DISTRICT
060905	BERKS	TILDEN TWP	HAMBURG AREA S D	1	0.5	0.5	0	0	52	0	12000	0	4	291		BERKS TAX COLLECTION DISTRICT
060906	BERKS	UPPER BERN TWP	HAMBURG AREA S D	1	0.5	0.5	0	0	52	0	12000	0	4	4		BERKS TAX COLLECTION DISTRICT
060907	BERKS	UPPER TULPEHOCKEN TWP	HAMBURG AREA S D	1	0.5	0.5	0	0	52	0	12000	0	4	4		BERKS TAX COLLECTION DISTRICT
060908	BERKS	WINDSOR TWP	HAMBURG AREA S D	1	0.5	0.5	0	0	0	0	0	0	4			BERKS TAX COLLECTION DISTRICT
061001	BERKS	ALBANY TWP	KUTZTOWN AREA S D	1	0.5	0.5	0	0	47	5	12000	0	4	0	0	BERKS TAX COLLECTION DISTRICT
061002	BERKS	GREENWICH TWP	KUTZTOWN AREA S D	1	0.5	0.5	0	0	5	5	0	0	4	0	0	BERKS TAX COLLECTION DISTRICT
061003	BERKS	KUTZTOWN BORO	KUTZTOWN AREA S D	1	0.5	0.5	0	0	47	5	12000	0	4	0	0	BERKS TAX COLLECTION DISTRICT
061004	BERKS	LENHARTSVILLE BORO	KUTZTOWN AREA S D	1	0.5	0.5	0	0	0	10	0	0	4		0	BERKS TAX COLLECTION DISTRICT
061005	BERKS	LYONS BORO	KUTZTOWN AREA S D	1	0.5	0.5	0	0	42	10	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
061006	BERKS	MAXATAWNY TWP	KUTZTOWN AREA S D	1	0.5	0.5	0	0	47	5	12000	0	4	0	0	BERKS TAX COLLECTION DISTRICT
061101	BERKS	LAURELDALE BORO	MUHLENBERG S D	1	0.5	0.5	0	0	47	5	12000	12000	4	4	4	BERKS TAX COLLECTION DISTRICT
061102	BERKS	MUHLENBERG TWP	MUHLENBERG S D	1	0.5	0.5	0	0	47	5	12000	12000	4	4	4	BERKS TAX COLLECTION DISTRICT
061201	BERKS	ALSACE TWP	OLEY VALLEY S D	1	0.5	0.5	0	0	0	0	0	0	4			BERKS TAX COLLECTION DISTRICT
061202	BERKS	OLEY TWP	OLEY VALLEY S D	1	0.5	0.5	0	0	52	0	12000	0	4	4		BERKS TAX COLLECTION DISTRICT
061203	BERKS	PIKE TWP	OLEY VALLEY S D	1	0.5	0.5	0	0	0	0	0	0	4			BERKS TAX COLLECTION DISTRICT
061204	BERKS	RUSCOMBMANOR TWP	OLEY VALLEY S D	0.5	0.5	0.5	0	0	0	0	0	0	4			BERKS TAX COLLECTION DISTRICT
061301	BERKS	READING CITY	READING S D	1	2.1	1.5	0	0	47	5	12000	0	4	2	2	BERKS TAX COLLECTION DISTRICT
061401	BERKS	BERN TWP	SCHUYLKILL VALLEY S D	1	0.5	0.5	0	0	52	0	12000	0	4	4		BERKS TAX COLLECTION DISTRICT
061402	BERKS	CENTERPORT BORO	SCHUYLKILL VALLEY S D	1	0.5	0.5	0	0	0	0	0	0	4			BERKS TAX COLLECTION DISTRICT
061403	BERKS	CENTRE TWP	SCHUYLKILL VALLEY S D	1	0.5	0.5	0	0	0	0	0	0	4			BERKS TAX COLLECTION DISTRICT
061404	BERKS	LEESPORT BORO	SCHUYLKILL VALLEY S D	1	0.5	0.5	0	0	52	0	12000	0	4	4		BERKS TAX COLLECTION DISTRICT
061405	BERKS	ONTELAUNEE TWP	SCHUYLKILL VALLEY S D	1	0.5	0.5	0	0	52	0	12000	0	4	4		BERKS TAX COLLECTION DISTRICT
061501	BERKS	BERNVILLE BORO	TULPEHOCKEN AREA S D	1	0.5	0.5	0	0	52	0	12000	0	4	4		BERKS TAX COLLECTION DISTRICT
061502	BERKS	BETHEL TWP	TULPEHOCKEN AREA S D	1	0.5	0.5	0	0	52	0	12000	0	4	4		BERKS TAX COLLECTION DISTRICT
061503	BERKS	JEFFERSON TWP	TULPEHOCKEN AREA S D	1	0.5	0.5	0	0	0	0	0	0	4			BERKS TAX COLLECTION DISTRICT
061504	BERKS	PENN TWP	TULPEHOCKEN AREA S D	1	0.5	0.5	0	0	0	0	0	0	4			BERKS TAX COLLECTION DISTRICT
061505	BERKS	TULPEHOCKEN TWP	TULPEHOCKEN AREA S D	1	0.5	0.5	0	0	52	0	12000	0	4	4		BERKS TAX COLLECTION DISTRICT
061601	BERKS	LOWER HEIDELBERG TWP	WILSON S D	1	0.5	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
061602	BERKS	SINKING SPRING BORO	WILSON S D	1	0.5	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
061603	BERKS	SPRING TWP	WILSON S D	1	0.5	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
061604	BERKS	WYOMISSING BORO	WILSON S D	1	0.5	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
061701	BERKS	WEST READING BORO	WYOMISSING AREA S D	1	0.5	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
061702	BERKS	WYOMISSING BORO	WYOMISSING AREA S D	1	0.5	0.5	0	0	47	5	12000	0	4	4	4	BERKS TAX COLLECTION DISTRICT
070101	BLAIR	ALTOONA CITY	ALTOONA AREA S D	1.4	1.2	0.5	0	0	47	5	12000	0	8	8	8	BLAIR TAX COLLECTION DISTRICT
070102	BLAIR	LOGAN TWP	ALTOONA AREA S D	1	0.5	0.5	0	0	47	5	12000	0	8	164	165	BLAIR TAX COLLECTION DISTRICT
070103	BLAIR	TYRONE TWP	ALTOONA AREA S D	1	0.5	0.5	0	0	0	5	0	0	8		298	BLAIR TAX COLLECTION DISTRICT
070201	BLAIR	ANTIS TWP	BELLWOOD-ANTIS S D	0	0.5	0.5	0	0	47	5	12000	1000	8	8	8	BLAIR TAX COLLECTION DISTRICT
070202	BLAIR	BELLWOOD BORO	BELLWOOD-ANTIS S D	1	0.5	0.5	0	0	30	5	12000	1000	8	8	8	BLAIR TAX COLLECTION DISTRICT
070301	BEDFORD	KIMMEL TWP	CLAYSBURG-KIMMEL S D	1	0.5	0.5	0	0	0	10	0	0	8		8	BLAIR TAX COLLECTION DISTRICT
070302	BLAIR	GREENFIELD TWP	CLAYSBURG-KIMMEL S D	1	0.5	0.5	0	0	47	5	12000	0	8	8	8	BLAIR TAX COLLECTION DISTRICT
070401	BLAIR	ALLEGHENY TWP	HOLLIDAYSBURG AREA S D	1	0.5	0.5	0	0	52	0	12000	0	8	9		BLAIR TAX COLLECTION DISTRICT
070402	BLAIR	BLAIR TWP	HOLLIDAYSBURG AREA S D	1	0.5	0.5	0	0	52	0	12000	0	8	8		BLAIR TAX COLLECTION DISTRICT
070403	BLAIR	DUNCANSVILLE BORO	HOLLIDAYSBURG AREA S D	1	0.5	0.5	0	0	52	0	12000	0	8	8		BLAIR TAX COLLECTION DISTRICT
070404	BLAIR	FRANKSTOWN TWP	HOLLIDAYSBURG AREA S D	1	0.5	0.5	0	0	0	0	0	0	8			BLAIR TAX COLLECTION DISTRICT
070405	BLAIR	HOLLIDAYSBURG BORO	HOLLIDAYSBURG AREA S D	1	0.5	0.5	0	0	52	0	12000	0	8	8		BLAIR TAX COLLECTION DISTRICT
070406	BLAIR	JUNIATA TWP	HOLLIDAYSBURG AREA S D	0	0.5	0.5	0	0	0	0	0	0	8			BLAIR TAX COLLECTION DISTRICT
070407	BLAIR	NEWRY BORO	HOLLIDAYSBURG AREA S D	1	0.5	0.5	0	0	30	0	12000	0	8	8		BLAIR TAX COLLECTION DISTRICT
070501	BLAIR	FREEDOM TWP	SPRING COVE S D	0	0.5	0.5	0	0	0	10	0	0	8		8	BLAIR TAX COLLECTION DISTRICT
070502	BLAIR	HUSTON TWP	SPRING COVE S D	1	0.5	0.5	0	0	0	10	0	0	8		8	BLAIR TAX COLLECTION DISTRICT
070503	BLAIR	MARTINSBURG BORO	SPRING COVE S D	1	0.5	0.5	0	0	47	5	12000	0	8	8	8	BLAIR TAX COLLECTION DISTRICT
070504	BLAIR	NORTH WOODBURY TWP	SPRING COVE S D	1	0.5	0.5	0	0	47	5	12000	0	8	8	8	BLAIR TAX COLLECTION DISTRICT
070505	BLAIR	ROARING SPRING BORO	SPRING COVE S D	0	0.5	0.5	0	0	47	5	12000	0	8	253	254	BLAIR TAX COLLECTION DISTRICT
070506	BLAIR	TAYLOR TWP	SPRING COVE S D	0	0.5	0.5	1000	0	47	5	12000	0	8	8	8	BLAIR TAX COLLECTION DISTRICT
070601	BLAIR	SNYDER TWP	TYRONE AREA S D	1	0.5	0.65	0	0	52	0	12000	0	8	8		BLAIR TAX COLLECTION DISTRICT
070602	BLAIR	TYRONE BORO	TYRONE AREA S D	1	1.25	0.65	0	0	52	0	12000	0	8	8		BLAIR TAX COLLECTION DISTRICT
070603	BLAIR	TYRONE TWP	TYRONE AREA S D	1	0.5	0.65	0	0	0	0	0	0	8			BLAIR TAX COLLECTION DISTRICT
070604	CENTRE	TAYLOR TWP	TYRONE AREA S D	0	0.5	0.65	0	0	0	0	0	0	8			BLAIR TAX COLLECTION DISTRICT
070605	HUNTINGDON	BIRMINGHAM BORO	TYRONE AREA S D	1	0.5	0.65	0	0	0	0	0	0	8			BLAIR TAX COLLECTION DISTRICT
070606	HUNTINGDON	FRANKLIN TWP	TYRONE AREA S D	1	0.5	0.65	0	0	0	0	0	0	8			BLAIR TAX COLLECTION DISTRICT
070607	HUNTINGDON	WARRIORS MARK TWP	TYRONE AREA S D	1	0.5	0.65	0	0	0	0	0	0	8			BLAIR TAX COLLECTION DISTRICT
070701	BLAIR	CATHARINE TWP	WILLIAMSBURG COMM S D	1	0.5	0.5	0	0	0	10	0	12000	8		50	BLAIR TAX COLLECTION DISTRICT
070702	BLAIR	WILLIAMSBURG BORO	WILLIAMSBURG COMM S D	0	0.5	0.5	0	0	47	5	12000	12000	8	8	333	BLAIR TAX COLLECTION DISTRICT
070703	BLAIR	WOODBURY TWP	WILLIAMSBURG COMM S D	1	0.5	0.5	0	0	47	5	12000	12000	8	8	337	BLAIR TAX COLLECTION DISTRICT
080101	BRADFORD	ATHENS BORO	ATHENS AREA S D	1	0.5	1.06	0	0	52	0	12000	0	0	0		BRADFORD TAX COLLECTION DISTRICT
080102	BRADFORD	ATHENS TWP	ATHENS AREA S D	1	0.5	1.06	0	0	52	0	12000	0	0	0		BRADFORD TAX COLLECTION DISTRICT
080103	BRADFORD	RIDGEBURY TWP	ATHENS AREA S D	1	0.5	1.06	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080104	BRADFORD	SHESHEQUIN TWP	ATHENS AREA S D	0	0.5	1.06	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080105	BRADFORD	SMITHFIELD TWP	ATHENS AREA S D	1	0.5	1.06	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080106	BRADFORD	ULSTER TWP	ATHENS AREA S D	1	0.5	1.06	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080201	BRADFORD	CANTON BORO	CANTON AREA S D	0	0.5	0.5	0	0	52	0	12000	0	0	0		BRADFORD TAX COLLECTION DISTRICT
080202	BRADFORD	CANTON TWP	CANTON AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080203	BRADFORD	LEROY TWP	CANTON AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080204	LYCOMING	MCINTYRE TWP	CANTON AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080205	LYCOMING	MCNETT TWP	CANTON AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080206	TIOGA	UNION TWP	CANTON AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080301	BRADFORD	LERAYSVILLE BORO	NORTHEAST BRADFORD S D	1	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080302	BRADFORD	ORWELL TWP	NORTHEAST BRADFORD S D	0.5	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080303	BRADFORD	PIKE TWP	NORTHEAST BRADFORD S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080304	BRADFORD	ROME BORO	NORTHEAST BRADFORD S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080305	BRADFORD	ROME TWP	NORTHEAST BRADFORD S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080306	BRADFORD	WARREN TWP	NORTHEAST BRADFORD S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080307	BRADFORD	WINDHAM TWP	NORTHEAST BRADFORD S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080401	BRADFORD	LITCHFIELD TWP	SAYRE AREA S D	0	0.5	1	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080402	BRADFORD	SAYRE BORO	SAYRE AREA S D	1	0.5	1	0	0	52	0	12000	0	0	0		BRADFORD TAX COLLECTION DISTRICT
080403	BRADFORD	SOUTH WAVERLY BORO	SAYRE AREA S D	1	0.5	1	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080501	BRADFORD	ASYLUM TWP	TOWANDA AREA S D	0	0.5	0.74	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080502	BRADFORD	FRANKLIN TWP	TOWANDA AREA S D	0	0.5	0.74	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080503	BRADFORD	MONROE BORO	TOWANDA AREA S D	0	0.5	0.74	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080504	BRADFORD	MONROE TWP	TOWANDA AREA S D	1	0.5	0.74	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080505	BRADFORD	NORTH TOWANDA TWP	TOWANDA AREA S D	1	0.5	0.74	0	0	52	0	12000	0	0	0		BRADFORD TAX COLLECTION DISTRICT
080506	BRADFORD	STANDING STONE TWP	TOWANDA AREA S D	1	0.5	0.74	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080507	BRADFORD	TOWANDA BORO	TOWANDA AREA S D	1	0.5	0.74	0	0	52	0	12000	0	0	0		BRADFORD TAX COLLECTION DISTRICT
080508	BRADFORD	TOWANDA TWP	TOWANDA AREA S D	0	0.5	0.74	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080509	BRADFORD	WYSOX TWP	TOWANDA AREA S D	1	0.5	0.74	0	0	52	0	12000	0	0	0		BRADFORD TAX COLLECTION DISTRICT
080601	BRADFORD	ALBA BORO	TROY AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080602	BRADFORD	ARMENIA TWP	TROY AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080603	BRADFORD	BURLINGTON BORO	TROY AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080604	BRADFORD	BURLINGTON TWP	TROY AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080605	BRADFORD	COLUMBIA TWP	TROY AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080606	BRADFORD	GRANVILLE TWP	TROY AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080607	BRADFORD	SOUTH CREEK TWP	TROY AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080608	BRADFORD	SPRINGFIELD TWP	TROY AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080609	BRADFORD	SYLVANIA BORO	TROY AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080610	BRADFORD	TROY BORO	TROY AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080611	BRADFORD	TROY TWP	TROY AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080612	BRADFORD	WELLS TWP	TROY AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080613	BRADFORD	WEST BURLINGTON TWP	TROY AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080701	BRADFORD	ALBANY TWP	WYALUSING AREA S D	0	0.5	0.94	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080702	BRADFORD	HERRICK TWP	WYALUSING AREA S D	0	0.5	0.94	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080703	BRADFORD	NEW ALBANY BORO	WYALUSING AREA S D	0	0.5	0.94	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080704	BRADFORD	OVERTON TWP	WYALUSING AREA S D	0	0.5	0.94	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080705	BRADFORD	STEVENS TWP	WYALUSING AREA S D	0	0.5	0.94	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080706	BRADFORD	TERRY TWP	WYALUSING AREA S D	0	0.5	0.94	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080707	BRADFORD	TUSCARORA TWP	WYALUSING AREA S D	0	0.5	0.94	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080708	BRADFORD	WILMOT TWP	WYALUSING AREA S D	0	0.5	0.94	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080709	BRADFORD	WYALUSING BORO	WYALUSING AREA S D	0	0.5	0.94	0	0	52	0	12000	0	0	0		BRADFORD TAX COLLECTION DISTRICT
080710	BRADFORD	WYALUSING TWP	WYALUSING AREA S D	0	0.5	0.94	0	0	52	0	12000	0	0	0		BRADFORD TAX COLLECTION DISTRICT
080711	WYOMING	BRAINTRIM TWP	WYALUSING AREA S D	1	0.5	0.94	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080712	WYOMING	LACEYVILLE BORO	WYALUSING AREA S D	0	0.5	0.94	0	0	0	0	0	0	0			BRADFORD TAX COLLECTION DISTRICT
080713	WYOMING	WINDHAM TWP	WYALUSING AREA S D	1	0.5	0.94	0	0	10	0	0	0	0	0		BRADFORD TAX COLLECTION DISTRICT
090101	BUCKS	BENSALEM TWP	BENSALEM TOWNSHIP S D	1	1	0	8000	0	47	5	12000	0	2	31	31	BUCKS TAX COLLECTION DISTRICT
090201	BUCKS	BRISTOL BORO	BRISTOL BORO S D	0	0	0	0	0	47	5	12000	12000	2	0	0	BUCKS TAX COLLECTION DISTRICT
090301	BUCKS	BRISTOL TWP	BRISTOL TOWNSHIP S D	0.5	0.5	0	0	0	47	5	12000	0	2	2	2	BUCKS TAX COLLECTION DISTRICT
090401	BUCKS	IVYLAND BORO	CENTENNIAL S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	BUCKS TAX COLLECTION DISTRICT
090402	BUCKS	UPPER SOUTHAMPTON TWP	CENTENNIAL S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	BUCKS TAX COLLECTION DISTRICT
090403	BUCKS	WARMINSTER TWP	CENTENNIAL S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	BUCKS TAX COLLECTION DISTRICT
090501	BUCKS	BUCKINGHAM TWP	CENTRAL BUCKS S D	1	0.5	0.5	0	0	10	0	12000	0	2	2		BUCKS TAX COLLECTION DISTRICT
090502	BUCKS	CHALFONT BORO	CENTRAL BUCKS S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		BUCKS TAX COLLECTION DISTRICT
090503	BUCKS	DOYLESTOWN BORO	CENTRAL BUCKS S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		BUCKS TAX COLLECTION DISTRICT
090504	BUCKS	DOYLESTOWN TWP	CENTRAL BUCKS S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		BUCKS TAX COLLECTION DISTRICT
090505	BUCKS	NEW BRITAIN BORO	CENTRAL BUCKS S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		BUCKS TAX COLLECTION DISTRICT
090506	BUCKS	NEW BRITAIN TWP	CENTRAL BUCKS S D	1	0.625	0.5	0	0	52	0	12000	0	2	2		BUCKS TAX COLLECTION DISTRICT
090507	BUCKS	PLUMSTEAD TWP	CENTRAL BUCKS S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		BUCKS TAX COLLECTION DISTRICT
090508	BUCKS	WARRINGTON TWP	CENTRAL BUCKS S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		BUCKS TAX COLLECTION DISTRICT
090509	BUCKS	WARWICK TWP	CENTRAL BUCKS S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		BUCKS TAX COLLECTION DISTRICT
090601	BUCKS	NEWTOWN BORO	COUNCIL ROCK S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	BUCKS TAX COLLECTION DISTRICT
090602	BUCKS	NEWTOWN TWP	COUNCIL ROCK S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	BUCKS TAX COLLECTION DISTRICT
090603	BUCKS	NORTHAMPTON TWP	COUNCIL ROCK S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	BUCKS TAX COLLECTION DISTRICT
090604	BUCKS	UPPER MAKEFIELD TWP	COUNCIL ROCK S D	1	0.5	0.5	0	0	0	10	0	0	2		2	BUCKS TAX COLLECTION DISTRICT
090605	BUCKS	WRIGHTSTOWN TWP	COUNCIL ROCK S D	1	0.5	0.5	0	0	0	10	0	0	2		2	BUCKS TAX COLLECTION DISTRICT
090701	BUCKS	MORRISVILLE BORO	MORRISVILLE BORO S D	1	1	0	0	0	0	0	0	0	2			BUCKS TAX COLLECTION DISTRICT
090801	BUCKS	HULMEVILLE BORO	NESHAMINY S D	1	1	0	12000	0	0	10	0	0	2		0	BUCKS TAX COLLECTION DISTRICT
090802	BUCKS	LANGHORNE BORO	NESHAMINY S D	1	1	0	12000	0	47	5	12000	0	2	0	0	BUCKS TAX COLLECTION DISTRICT
090803	BUCKS	LANGHORNE MANOR BORO	NESHAMINY S D	0.5	0.5	0	0	0	0	10	0	0	2		0	BUCKS TAX COLLECTION DISTRICT
090804	BUCKS	LOWER SOUTHAMPTON TWP	NESHAMINY S D	1	1	0	0	0	47	5	12000	0	2	0	0	BUCKS TAX COLLECTION DISTRICT
090805	BUCKS	MIDDLETOWN TWP	NESHAMINY S D	1	1	0	12000	0	47	5	12000	0	2	0	0	BUCKS TAX COLLECTION DISTRICT
090806	BUCKS	PENNDEL BORO	NESHAMINY S D	1	1	0	12000	0	47	5	12000	0	2	0	0	BUCKS TAX COLLECTION DISTRICT
090901	BUCKS	NEW HOPE BORO	NEW HOPE-SOLEBURY S D	1	0.5	0.5	0	0	10	0	0	0	2	2		BUCKS TAX COLLECTION DISTRICT
090902	BUCKS	SOLEBURY TWP	NEW HOPE-SOLEBURY S D	1	0.5	0.5	5000	0	52	0	12000	0	2	2		BUCKS TAX COLLECTION DISTRICT
091001	BUCKS	BRIDGETON TWP	PALISADES S D	1	0.5	0.5	0	0	0	0	0	0	2			BUCKS TAX COLLECTION DISTRICT
091002	BUCKS	DURHAM TWP	PALISADES S D	1	0.5	0.5	0	0	0	0	0	0	2			BUCKS TAX COLLECTION DISTRICT
091003	BUCKS	NOCKAMIXON TWP	PALISADES S D	1	0.75	0.5	0	0	52	0	12000	0	2	0		BUCKS TAX COLLECTION DISTRICT
091004	BUCKS	RIEGELSVILLE BORO	PALISADES S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		BUCKS TAX COLLECTION DISTRICT
091005	BUCKS	SPRINGFIELD TWP	PALISADES S D	1	0.75	0.5	0	0	52	0	12000	0	2	0		BUCKS TAX COLLECTION DISTRICT
091006	BUCKS	TINICUM TWP	PALISADES S D	1	0.75	0.5	0	0	0	0	0	0	2			BUCKS TAX COLLECTION DISTRICT
091101	BUCKS	BEDMINSTER TWP	PENNRIDGE S D	1	0.75	1	0	0	0	5	0	12000	2		0	BUCKS TAX COLLECTION DISTRICT
091102	BUCKS	DUBLIN BORO	PENNRIDGE S D	1	0.5	1	0	0	47	5	12000	12000	2	2	2	BUCKS TAX COLLECTION DISTRICT
091103	BUCKS	EAST ROCKHILL TWP	PENNRIDGE S D	1	0.75	1	1750	0	47	5	12000	12000	2	2	2	BUCKS TAX COLLECTION DISTRICT
091104	BUCKS	HILLTOWN TWP	PENNRIDGE S D	1	0.5	1	0	0	47	5	12000	12000	2	2	2	BUCKS TAX COLLECTION DISTRICT
091105	BUCKS	PERKASIE BORO	PENNRIDGE S D	1	0.5	1	0	0	47	5	12000	12000	2	2	2	BUCKS TAX COLLECTION DISTRICT
091106	BUCKS	SELLERSVILLE BORO	PENNRIDGE S D	1	0.5	1	0	0	47	5	12000	12000	2	2	2	BUCKS TAX COLLECTION DISTRICT
091107	BUCKS	SILVERDALE BORO	PENNRIDGE S D	1	0.5	1	0	0	47	5	12000	12000	2	2	2	BUCKS TAX COLLECTION DISTRICT
091108	BUCKS	WEST ROCKHILL TWP	PENNRIDGE S D	1	0.75	1	0	0	47	5	12000	12000	2	2	2	BUCKS TAX COLLECTION DISTRICT
091201	BUCKS	FALLS TWP	PENNSBURY S D	1	1	0	8000	0	52	0	12000	0	2	105		BUCKS TAX COLLECTION DISTRICT
091202	BUCKS	LOWER MAKEFIELD TWP	PENNSBURY S D	0	0	0	0	0	52	0	12000	0	2	0		BUCKS TAX COLLECTION DISTRICT
091203	BUCKS	TULLYTOWN BORO	PENNSBURY S D	1	1	0	12000	0	52	0	12000	0	2	293		BUCKS TAX COLLECTION DISTRICT
091204	BUCKS	YARDLEY BORO	PENNSBURY S D	1	1	0	0	0	0	0	0	0	2			BUCKS TAX COLLECTION DISTRICT
091301	BUCKS	HAYCOCK TWP	QUAKERTOWN COMM S D	0	0.5	1	0	0	0	0	0	0	2			BUCKS TAX COLLECTION DISTRICT
091302	BUCKS	MILFORD TWP	QUAKERTOWN COMM S D	1	0.75	1	0	0	0	0	0	0	2			BUCKS TAX COLLECTION DISTRICT
091303	BUCKS	QUAKERTOWN BORO	QUAKERTOWN COMM S D	1	0.5	1	0	0	52	0	12000	0	2	0		BUCKS TAX COLLECTION DISTRICT
091304	BUCKS	RICHLAND TWP	QUAKERTOWN COMM S D	1	0.6	1	0	0	52	0	12000	0	2	2		BUCKS TAX COLLECTION DISTRICT
091305	BUCKS	RICHLANDTOWN BORO	QUAKERTOWN COMM S D	1	0.5	1	0	0	52	0	12000	0	2	2		BUCKS TAX COLLECTION DISTRICT
091306	BUCKS	TRUMBAUERSVILLE BORO	QUAKERTOWN COMM S D	1	0.5	1	0	0	0	0	0	0	2			BUCKS TAX COLLECTION DISTRICT
100101	BUTLER	BUTLER CITY	BUTLER AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100102	BUTLER	BUTLER TWP	BUTLER AREA S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100103	BUTLER	CENTER TWP	BUTLER AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100104	BUTLER	CLEARFIELD TWP	BUTLER AREA S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100105	BUTLER	CONNOQUENESSING BORO	BUTLER AREA S D	0	0.5	0.5	0	0	0	5	0	0	0		0	BUTLER TAX COLLECTION DISTRICT
100106	BUTLER	CONNOQUENESSING TWP	BUTLER AREA S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100107	BUTLER	EAST BUTLER BORO	BUTLER AREA S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100108	BUTLER	OAKLAND TWP	BUTLER AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100109	BUTLER	SUMMIT TWP	BUTLER AREA S D	0	0.5	0.5	0	0	47	5	12000	0	0	286	0	BUTLER TAX COLLECTION DISTRICT
100201	ARMSTRONG	FREEPORT BORO	FREEPORT AREA S D	0	0.5	0.5	0	0	47	5	12000	1000	0	0	0	BUTLER TAX COLLECTION DISTRICT
100202	ARMSTRONG	SOUTH BUFFALO TWP	FREEPORT AREA S D	1	0.5	0.5	0	0	47	5	12000	1000	0	0	0	BUTLER TAX COLLECTION DISTRICT
100203	BUTLER	BUFFALO TWP	FREEPORT AREA S D	1	0.5	0.5	0	0	47	5	12000	1000	0	0	0	BUTLER TAX COLLECTION DISTRICT
100301	ARMSTRONG	BRADYS BEND TWP	KARNS CITY AREA S D	1	0.5	0.5	0	0	0	5	0	0	0		0	BUTLER TAX COLLECTION DISTRICT
100302	ARMSTRONG	PERRY TWP	KARNS CITY AREA S D	1	0.5	0.5	0	0	0	5	0	0	0		0	BUTLER TAX COLLECTION DISTRICT
100303	ARMSTRONG	SUGARCREEK TWP	KARNS CITY AREA S D	1	0.5	0.5	0	0	0	5	0	0	0		0	BUTLER TAX COLLECTION DISTRICT
100304	BUTLER	BRUIN BORO	KARNS CITY AREA S D	0	0.5	0.5	0	0	0	5	0	0	0		0	BUTLER TAX COLLECTION DISTRICT
100305	BUTLER	CHICORA BORO	KARNS CITY AREA S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100306	BUTLER	DONEGAL TWP	KARNS CITY AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100307	BUTLER	FAIRVIEW BORO	KARNS CITY AREA S D	0.5	0.5	0.5	0	0	0	5	0	0	0		0	BUTLER TAX COLLECTION DISTRICT
100308	BUTLER	FAIRVIEW TWP	KARNS CITY AREA S D	0	0.5	0.5	0	0	0	5	0	0	0		0	BUTLER TAX COLLECTION DISTRICT
100309	BUTLER	KARNS CITY BORO	KARNS CITY AREA S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100310	BUTLER	PARKER TWP	KARNS CITY AREA S D	0.5	0.5	0.5	0	0	0	5	0	0	0		0	BUTLER TAX COLLECTION DISTRICT
100311	BUTLER	PETROLIA BORO	KARNS CITY AREA S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100312	CLARION	BRADY TWP	KARNS CITY AREA S D	0	0.5	0.5	0	0	0	5	0	0	0		0	BUTLER TAX COLLECTION DISTRICT
100313	CLARION	EAST BRADY BORO	KARNS CITY AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100401	BUTLER	ADAMS TWP	MARS AREA S D	1	0.5	0.5	5000	0	0	10	0	0	0		0	BUTLER TAX COLLECTION DISTRICT
100402	BUTLER	MARS BORO	MARS AREA S D	0	0.5	0.5	0	0	5	5	0	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100403	BUTLER	MIDDLESEX TWP	MARS AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100404	BUTLER	VALENCIA BORO	MARS AREA S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100501	BUTLER	CHERRY TWP	MONITEAU S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100502	BUTLER	CHERRY VALLEY BORO	MONITEAU S D	0	0.5	0.5	0	0	0	10	0	0	0		0	BUTLER TAX COLLECTION DISTRICT
100503	BUTLER	CLAY TWP	MONITEAU S D	0	0.5	0.5	0	0	42	10	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100504	BUTLER	CONCORD TWP	MONITEAU S D	1	0.5	0.5	0	0	0	10	0	0	0		0	BUTLER TAX COLLECTION DISTRICT
100505	BUTLER	EAU CLAIRE BORO	MONITEAU S D	0	0.5	0.5	0	0	5	5	0	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100506	BUTLER	MARION TWP	MONITEAU S D	0.5	0.5	0.5	0	0	42	10	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100507	BUTLER	VENANGO TWP	MONITEAU S D	1	0.5	0.5	0	0	0	10	0	0	0		0	BUTLER TAX COLLECTION DISTRICT
100508	BUTLER	WASHINGTON TWP	MONITEAU S D	0	0.5	0.5	0	0	0	10	0	0	0		0	BUTLER TAX COLLECTION DISTRICT
100509	BUTLER	WEST SUNBURY BORO	MONITEAU S D	0	0.5	0.5	0	0	0	10	0	0	0		0	BUTLER TAX COLLECTION DISTRICT
100601	BUTLER	BRADY TWP	SLIPPERY ROCK A S D	1	0.5	0.5	0	0	0	0	0	0	0			BUTLER TAX COLLECTION DISTRICT
100602	BUTLER	FRANKLIN TWP	SLIPPERY ROCK A S D	0	0.5	0.5	0	0	0	0	0	0	0			BUTLER TAX COLLECTION DISTRICT
100603	BUTLER	HARRISVILLE BORO	SLIPPERY ROCK A S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		BUTLER TAX COLLECTION DISTRICT
100604	BUTLER	MERCER TWP	SLIPPERY ROCK A S D	0	0.5	0.5	0	0	0	0	0	0	0			BUTLER TAX COLLECTION DISTRICT
100605	BUTLER	MUDDY CREEK TWP	SLIPPERY ROCK A S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		BUTLER TAX COLLECTION DISTRICT
100606	BUTLER	PORTERSVILLE BORO	SLIPPERY ROCK A S D	0	0.5	0.5	0	0	52	0	12000	0	0	243		BUTLER TAX COLLECTION DISTRICT
100607	BUTLER	PROSPECT BORO	SLIPPERY ROCK A S D	0	0.5	0.5	0	0	0	0	0	0	0			BUTLER TAX COLLECTION DISTRICT
100608	BUTLER	SLIPPERY ROCK BORO	SLIPPERY ROCK A S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		BUTLER TAX COLLECTION DISTRICT
100609	BUTLER	SLIPPERY ROCK TWP	SLIPPERY ROCK A S D	1	0.5	0.5	0	0	0	0	0	0	0			BUTLER TAX COLLECTION DISTRICT
100610	BUTLER	WEST LIBERTY BORO	SLIPPERY ROCK A S D	0	0.5	0.5	0	0	0	0	0	0	0			BUTLER TAX COLLECTION DISTRICT
100611	BUTLER	WORTH TWP	SLIPPERY ROCK A S D	0.5	0.5	0.5	0	0	0	0	0	0	0			BUTLER TAX COLLECTION DISTRICT
100701	BUTLER	CLINTON TWP	KNOCH SD	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100702	BUTLER	JEFFERSON TWP	KNOCH SD	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100703	BUTLER	PENN TWP	KNOCH SD	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100704	BUTLER	SAXONBURG BORO	KNOCH SD	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100705	BUTLER	WINFIELD TWP	KNOCH SD	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	BUTLER TAX COLLECTION DISTRICT
100801	BUTLER	CALLERY BORO	SENECA VALLEY S D	0	0.5	0.5	0	0	52	0	12000	0	0	0		BUTLER TAX COLLECTION DISTRICT
100802	BUTLER	CRANBERRY TWP	SENECA VALLEY S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		BUTLER TAX COLLECTION DISTRICT
100803	BUTLER	EVANS CITY BORO	SENECA VALLEY S D	0	0.5	0.5	0	0	52	0	12000	0	0	0		BUTLER TAX COLLECTION DISTRICT
100804	BUTLER	FORWARD TWP	SENECA VALLEY S D	0	0.5	0.5	0	0	26	0	12000	0	0	0		BUTLER TAX COLLECTION DISTRICT
100805	BUTLER	HARMONY BORO	SENECA VALLEY S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		BUTLER TAX COLLECTION DISTRICT
100806	BUTLER	JACKSON TWP	SENECA VALLEY S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		BUTLER TAX COLLECTION DISTRICT
100807	BUTLER	LANCASTER TWP	SENECA VALLEY S D	0.5	0.5	0.5	0	0	52	0	12000	0	0	0		BUTLER TAX COLLECTION DISTRICT
100808	BUTLER	SEVEN FIELDS BORO	SENECA VALLEY S D	0.5	0.5	0.5	0	0	52	0	12000	0	0	0		BUTLER TAX COLLECTION DISTRICT
100809	BUTLER	ZELIENOPLE BORO	SENECA VALLEY S D	0.5	0.5	0.5	0	0	52	0	12000	0	0	0		BUTLER TAX COLLECTION DISTRICT
110101	CAMBRIA	BLACKLICK TWP	BLACKLICK VALLEY S D	0.5	0.5	0.5	0	0	0	0	0	0	0			CAMBRIA TAX COLLECTION DISTRICT
110102	CAMBRIA	NANTY GLO BORO	BLACKLICK VALLEY S D	1	0.5	0.5	0	0	52	0	12000	0	0	208		CAMBRIA TAX COLLECTION DISTRICT
110103	CAMBRIA	VINTONDALE BORO	BLACKLICK VALLEY S D	1	0.5	0.5	0	0	0	0	0	0	0			CAMBRIA TAX COLLECTION DISTRICT
110201	CAMBRIA	CARROLLTOWN BORO	CAMBRIA HEIGHTS S D	1	0.5	0.5	0	0	52	0	12000	0	0	48		CAMBRIA TAX COLLECTION DISTRICT
110202	CAMBRIA	CHEST SPRINGS BORO	CAMBRIA HEIGHTS S D	0	0.5	0.5	0	0	0	0	0	0	0			CAMBRIA TAX COLLECTION DISTRICT
110203	CAMBRIA	CHEST TWP	CAMBRIA HEIGHTS S D	0.5	0.5	0.5	0	0	0	0	0	0	0			CAMBRIA TAX COLLECTION DISTRICT
110204	CAMBRIA	CLEARFIELD TWP	CAMBRIA HEIGHTS S D	1	0.5	0.5	0	0	0	0	0	0	0			CAMBRIA TAX COLLECTION DISTRICT
110205	CAMBRIA	EAST CARROLL TWP	CAMBRIA HEIGHTS S D	0.5	0.5	0.5	0	0	0	0	0	0	0			CAMBRIA TAX COLLECTION DISTRICT
110206	CAMBRIA	ELDER TWP	CAMBRIA HEIGHTS S D	1	0.5	0.5	0	0	52	0	12000	0	0	97		CAMBRIA TAX COLLECTION DISTRICT
110207	CAMBRIA	HASTINGS BORO	CAMBRIA HEIGHTS S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		CAMBRIA TAX COLLECTION DISTRICT
110208	CAMBRIA	PATTON BORO	CAMBRIA HEIGHTS S D	1	0.5	0.5	0	0	10	0	0	0	0	0		CAMBRIA TAX COLLECTION DISTRICT
110209	CAMBRIA	WEST CARROLL TWP	CAMBRIA HEIGHTS S D	0	0.5	0.5	0	0	10	0	0	0	0	0		CAMBRIA TAX COLLECTION DISTRICT
110301	CAMBRIA	CAMBRIA TWP	CENTRAL CAMBRIA S D	0.5	0.5	0.5	0	0	20	5	12000	0	0	45	45	CAMBRIA TAX COLLECTION DISTRICT
110302	CAMBRIA	EBENSBURG BORO	CENTRAL CAMBRIA S D	1	0.5	0.5	0	0	47	5	12000	0	0	94	95	CAMBRIA TAX COLLECTION DISTRICT
110303	CAMBRIA	JACKSON TWP	CENTRAL CAMBRIA S D	0.5	0.5	0.5	0	0	15	5	12000	0	0	0	0	CAMBRIA TAX COLLECTION DISTRICT
110401	CAMBRIA	CONEMAUGH TWP	CONEMAUGH VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	0	60	60	CAMBRIA TAX COLLECTION DISTRICT
110402	CAMBRIA	DAISYTOWN BORO	CONEMAUGH VALLEY S D	1	0.5	0.5	0	0	0	10	0	0	0		74	CAMBRIA TAX COLLECTION DISTRICT
110403	CAMBRIA	EAST CONEMAUGH BORO	CONEMAUGH VALLEY S D	1	0.5	0.5	0	0	5	5	0	0	0	84	84	CAMBRIA TAX COLLECTION DISTRICT
110404	CAMBRIA	EAST TAYLOR TWP	CONEMAUGH VALLEY S D	1	0.5	0.5	0	0	5	5	0	0	0	92	93	CAMBRIA TAX COLLECTION DISTRICT
110405	CAMBRIA	FRANKLIN BORO	CONEMAUGH VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	CAMBRIA TAX COLLECTION DISTRICT
110501	CAMBRIA	BROWNSTOWN BORO	FERNDALE AREA S D	1	0.5	0.5	0	0	10	0	0	0	0	36		CAMBRIA TAX COLLECTION DISTRICT
110502	CAMBRIA	DALE BORO	FERNDALE AREA S D	1	0.5	0.5	0	0	10	0	0	0	0	75		CAMBRIA TAX COLLECTION DISTRICT
110503	CAMBRIA	FERNDALE BORO	FERNDALE AREA S D	0.5	0.5	0.5	0	0	52	0	12000	0	0	107		CAMBRIA TAX COLLECTION DISTRICT
110504	CAMBRIA	LORAIN BORO	FERNDALE AREA S D	1	0.5	0.5	0	0	10	0	0	0	0	167		CAMBRIA TAX COLLECTION DISTRICT
110505	CAMBRIA	MIDDLE TAYLOR TWP	FERNDALE AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			CAMBRIA TAX COLLECTION DISTRICT
110601	CAMBRIA	ADAMS TWP	FOREST HILLS S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		CAMBRIA TAX COLLECTION DISTRICT
110602	CAMBRIA	CROYLE TWP	FOREST HILLS S D	1	0.5	0.5	0	0	52	0	12000	0	0	72		CAMBRIA TAX COLLECTION DISTRICT
110603	CAMBRIA	EHRENFELD BORO	FOREST HILLS S D	1	0.5	0.5	0	0	10	0	0	0	0	96		CAMBRIA TAX COLLECTION DISTRICT
110604	CAMBRIA	SOUTH FORK BORO	FOREST HILLS S D	1	0.5	0.5	0	0	52	0	12000	0	0	277		CAMBRIA TAX COLLECTION DISTRICT
110605	CAMBRIA	SUMMERHILL BORO	FOREST HILLS S D	1	0.5	0.5	0	0	0	0	0	0	0			CAMBRIA TAX COLLECTION DISTRICT
110606	CAMBRIA	SUMMERHILL TWP	FOREST HILLS S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		CAMBRIA TAX COLLECTION DISTRICT
110607	CAMBRIA	WILMORE BORO	FOREST HILLS S D	0	0.5	0.5	0	0	0	0	0	0	0			CAMBRIA TAX COLLECTION DISTRICT
110701	CAMBRIA	GEISTOWN BORO	GREATER JOHNSTOWN S D	0	0.5	0.5	0	0	47	5	12000	0	0	120	120	CAMBRIA TAX COLLECTION DISTRICT
110702	CAMBRIA	JOHNSTOWN CITY	GREATER JOHNSTOWN S D	1	1	0.5	0	0	47	5	12000	0	0	0	0	CAMBRIA TAX COLLECTION DISTRICT
110703	CAMBRIA	LOWER YODER TWP	GREATER JOHNSTOWN S D	0	0.5	0.5	0	0	47	5	12000	0	0	174	175	CAMBRIA TAX COLLECTION DISTRICT
110704	CAMBRIA	STONYCREEK TWP	GREATER JOHNSTOWN S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	CAMBRIA TAX COLLECTION DISTRICT
110705	CAMBRIA	WEST TAYLOR TWP	GREATER JOHNSTOWN S D	0	0.5	0.5	0	0	47	5	12000	0	0	331	331	CAMBRIA TAX COLLECTION DISTRICT
110801	CAMBRIA	BARR TWP	NORTHERN CAMBRIA S D	0	0.5	0.5	0	0	5	5	0	0	0	25	26	CAMBRIA TAX COLLECTION DISTRICT
110802	CAMBRIA	NORTHERN CAMBRIA BORO	NORTHERN CAMBRIA S D	1	0.5	0.5	0	0	47	5	12000	0	0	221	26	CAMBRIA TAX COLLECTION DISTRICT
110803	CAMBRIA	SUSQUEHANNA TWP	NORTHERN CAMBRIA S D	1	0.5	0.5	0	0	5	5	0	0	0	288	26	CAMBRIA TAX COLLECTION DISTRICT
110901	CAMBRIA	ALLEGHENY TWP	PENN CAMBRIA S D	0.5	0.5	0.5	0	0	5	5	0	0	0	10	11	CAMBRIA TAX COLLECTION DISTRICT
110902	CAMBRIA	ASHVILLE BORO	PENN CAMBRIA S D	0.5	0.5	0.5	0	0	5	5	0	0	0	18	0	CAMBRIA TAX COLLECTION DISTRICT
110903	CAMBRIA	CRESSON BORO	PENN CAMBRIA S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	CAMBRIA TAX COLLECTION DISTRICT
110904	CAMBRIA	CRESSON TWP	PENN CAMBRIA S D	0.5	0.5	0.5	0	0	5	5	0	0	0	0	0	CAMBRIA TAX COLLECTION DISTRICT
110905	CAMBRIA	DEAN TWP	PENN CAMBRIA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	CAMBRIA TAX COLLECTION DISTRICT
110906	CAMBRIA	GALLITZIN BORO	PENN CAMBRIA S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	CAMBRIA TAX COLLECTION DISTRICT
110907	CAMBRIA	GALLITZIN TWP	PENN CAMBRIA S D	0	0.5	0.5	0	0	0	5	0	0	0		119	CAMBRIA TAX COLLECTION DISTRICT
110908	CAMBRIA	LILLY BORO	PENN CAMBRIA S D	0.5	0.5	0.5	0	0	25	5	12000	0	0	161	11	CAMBRIA TAX COLLECTION DISTRICT
110909	CAMBRIA	LORETTO BORO	PENN CAMBRIA S D	0	0.5	0.5	0	0	47	5	12000	0	0	168	11	CAMBRIA TAX COLLECTION DISTRICT
110910	CAMBRIA	MUNSTER TWP	PENN CAMBRIA S D	0.5	0.5	0.5	0	0	0	5	0	0	0		11	CAMBRIA TAX COLLECTION DISTRICT
110911	CAMBRIA	SANKERTOWN BORO	PENN CAMBRIA S D	1	0.5	0.5	0	0	5	5	0	0	0	263	264	CAMBRIA TAX COLLECTION DISTRICT
110912	BLAIR / CAMBRIA	TUNNELHILL BORO	PENN CAMBRIA S D	0.5	0.5	0.5	0	0	5	5	0	0	0	294	11	CAMBRIA TAX COLLECTION DISTRICT
110913	CAMBRIA	WASHINGTON TWP	PENN CAMBRIA S D	0	0.5	0.5	0	0	5	5	0	0	0	317	11	CAMBRIA TAX COLLECTION DISTRICT
111002	CAMBRIA	PORTAGE BORO	PORTAGE AREA S D	1	1	0.5	0	0	47	5	12000	12000	0	0	0	CAMBRIA TAX COLLECTION DISTRICT
111003	CAMBRIA	PORTAGE TWP	PORTAGE AREA S D	1	0.5	0.5	0	0	5	5	0	12000	0	0	0	CAMBRIA TAX COLLECTION DISTRICT
111101	CAMBRIA	GEISTOWN BORO	RICHLAND S D	0	0.5	0.5	0	0	47	5	12000	0	0	120	120	CAMBRIA TAX COLLECTION DISTRICT
111102	CAMBRIA	RICHLAND TWP	RICHLAND S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	CAMBRIA TAX COLLECTION DISTRICT
111201	CAMBRIA	SOUTHMONT BORO	WESTMONT HILLTOP S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		CAMBRIA TAX COLLECTION DISTRICT
111202	CAMBRIA	UPPER YODER TWP	WESTMONT HILLTOP S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		CAMBRIA TAX COLLECTION DISTRICT
111203	CAMBRIA	WESTMONT BORO	WESTMONT HILLTOP S D	0	0.5	0.5	0	0	52	0	12000	0	0	332		CAMBRIA TAX COLLECTION DISTRICT
120101	CAMERON	DRIFTWOOD BORO	CAMERON CO S D	1	0.5	0.5	0	0	10	0	0	0	2	81		CAMERON TAX COLLECTION DISTRICT
120102	CAMERON	EMPORIUM BORO	CAMERON CO S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		CAMERON TAX COLLECTION DISTRICT
120103	CAMERON	GIBSON TWP	CAMERON CO S D	0	0.5	0.5	0	0	0	0	0	0	2			CAMERON TAX COLLECTION DISTRICT
120104	CAMERON	GROVE TWP	CAMERON CO S D	0	0.5	0.5	0	0	0	0	0	0	2			CAMERON TAX COLLECTION DISTRICT
120105	CAMERON	LUMBER TWP	CAMERON CO S D	0.5	0.5	0.5	0	0	10	0	0	0	2	178		CAMERON TAX COLLECTION DISTRICT
120106	CAMERON	PORTAGE TWP	CAMERON CO S D	0.5	0.5	0.5	0	0	0	0	0	0	2			CAMERON TAX COLLECTION DISTRICT
120107	CAMERON	SHIPPEN TWP	CAMERON CO S D	1	0.5	0.5	0	0	0	0	0	0	2			CAMERON TAX COLLECTION DISTRICT
130101	CARBON	JIM THORPE BORO	JIM THORPE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	CARBON TAX COLLECTION DISTRICT
130102	CARBON	KIDDER TWP	JIM THORPE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	CARBON TAX COLLECTION DISTRICT
130103	CARBON	PENN FOREST TWP	JIM THORPE AREA S D	1	0.5	0.5	0	0	0	10	0	0	0		0	CARBON TAX COLLECTION DISTRICT
130201	CARBON	EAST PENN TWP	LEHIGHTON AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		CARBON TAX COLLECTION DISTRICT
130202	CARBON	FRANKLIN TWP	LEHIGHTON AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		CARBON TAX COLLECTION DISTRICT
130203	CARBON	LEHIGHTON BORO	LEHIGHTON AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		CARBON TAX COLLECTION DISTRICT
130204	CARBON	MAHONING TWP	LEHIGHTON AREA S D	1	0.5	0.5	0	0	50	0	12000	0	0	182		CARBON TAX COLLECTION DISTRICT
130205	CARBON	PARRYVILLE BORO	LEHIGHTON AREA S D	1	0.5	0.5	0	0	10	0	0	0	0	0		CARBON TAX COLLECTION DISTRICT
130206	CARBON	WEISSPORT BORO	LEHIGHTON AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		CARBON TAX COLLECTION DISTRICT
130301	CARBON	BOWMANSTOWN BORO	PALMERTON AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	CARBON TAX COLLECTION DISTRICT
130302	CARBON	LOWER TOWAMENSING TWP	PALMERTON AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	CARBON TAX COLLECTION DISTRICT
130303	CARBON	PALMERTON BORO	PALMERTON AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	CARBON TAX COLLECTION DISTRICT
130304	CARBON	TOWAMENSING TWP	PALMERTON AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	CARBON TAX COLLECTION DISTRICT
130401	CARBON	LANSFORD BORO	PANTHER VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	CARBON TAX COLLECTION DISTRICT
130402	CARBON	NESQUEHONING BORO	PANTHER VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	CARBON TAX COLLECTION DISTRICT
130403	CARBON	SUMMIT HILL BORO	PANTHER VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	CARBON TAX COLLECTION DISTRICT
130404	SCHUYLKILL	COALDALE BORO	PANTHER VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	CARBON TAX COLLECTION DISTRICT
130501	CARBON	EAST SIDE BORO	WEATHERLY AREA S D	1	0.5	0.5	0	0	10	0	0	0	0	0		CARBON TAX COLLECTION DISTRICT
130502	CARBON	KIDDER TWP	WEATHERLY AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		CARBON TAX COLLECTION DISTRICT
130503	CARBON	LAUSANNE TWP	WEATHERLY AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			CARBON TAX COLLECTION DISTRICT
130504	CARBON	LEHIGH TWP	WEATHERLY AREA S D	1	0.5	0.5	0	0	10	0	0	0	0	0		CARBON TAX COLLECTION DISTRICT
130505	CARBON	PACKER TWP	WEATHERLY AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			CARBON TAX COLLECTION DISTRICT
130506	CARBON	WEATHERLY BORO	WEATHERLY AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		CARBON TAX COLLECTION DISTRICT
140101	CENTRE	BOGGS TWP	BALD EAGLE AREA S D	0.5	0.5	2.05	0	0	47	5	12000	0	29	29	29	CENTRE TAX COLLECTION DISTRICT
140102	CENTRE	BURNSIDE TWP	BALD EAGLE AREA S D	0.5	0.5	2.05	0	0	0	10	0	0	29		29	CENTRE TAX COLLECTION DISTRICT
140103	CENTRE	HOWARD BORO	BALD EAGLE AREA S D	0.5	0.5	2.05	0	0	0	10	0	0	29		29	CENTRE TAX COLLECTION DISTRICT
140104	CENTRE	HOWARD TWP	BALD EAGLE AREA S D	0.5	0.5	2.05	0	0	0	10	0	0	29		29	CENTRE TAX COLLECTION DISTRICT
140105	CENTRE	HUSTON TWP	BALD EAGLE AREA S D	0.5	0.5	2.05	0	0	0	10	0	0	29		29	CENTRE TAX COLLECTION DISTRICT
140106	CENTRE	MILESBURG BORO	BALD EAGLE AREA S D	0.5	0.5	2.05	0	0	0	10	0	0	29		29	CENTRE TAX COLLECTION DISTRICT
140107	CENTRE	PORT MATILDA BORO	BALD EAGLE AREA S D	0	0.5	2.05	0	0	0	10	0	0	29		29	CENTRE TAX COLLECTION DISTRICT
140108	CENTRE	SNOW SHOE BORO	BALD EAGLE AREA S D	1	0.5	2.05	0	0	0	10	0	0	29		29	CENTRE TAX COLLECTION DISTRICT
140109	CENTRE	SNOW SHOE TWP	BALD EAGLE AREA S D	1	0.5	2.05	0	0	5	5	1500	0	29	29	29	CENTRE TAX COLLECTION DISTRICT
140110	CENTRE	UNION TWP	BALD EAGLE AREA S D	1	0.5	2.05	0	0	0	10	0	0	29		29	CENTRE TAX COLLECTION DISTRICT
140111	CENTRE	UNIONVILLE BORO	BALD EAGLE AREA S D	1	0.5	2.05	0	0	0	10	0	0	29		29	CENTRE TAX COLLECTION DISTRICT
140112	CENTRE	WORTH TWP	BALD EAGLE AREA S D	0	0.5	2.05	0	0	0	10	0	0	29		29	CENTRE TAX COLLECTION DISTRICT
140201	CENTRE	BELLEFONTE BORO	BELLEFONTE AREA S D	1	0.6	1.05	0	0	47	5	12000	12000	29	29	29	CENTRE TAX COLLECTION DISTRICT
140202	CENTRE	BENNER TWP	BELLEFONTE AREA S D	0.5	0.5	1.05	0	0	47	5	12000	12000	29	29	29	CENTRE TAX COLLECTION DISTRICT
140203	CENTRE	MARION TWP	BELLEFONTE AREA S D	0.5	0.5	1.05	0	0	0	10	0	12000	29		29	CENTRE TAX COLLECTION DISTRICT
140204	CENTRE	SPRING TWP	BELLEFONTE AREA S D	0.5	0.5	1.05	0	0	47	5	12000	12000	29	29	29	CENTRE TAX COLLECTION DISTRICT
140205	CENTRE	WALKER TWP	BELLEFONTE AREA S D	0.5	0.5	1.05	0	0	0	10	0	12000	29		29	CENTRE TAX COLLECTION DISTRICT
140301	CENTRE	CENTRE HALL BORO	PENNS VALLEY AREA S D	0.5	0.5	1.3	0	0	10	0	0	0	29	54		CENTRE TAX COLLECTION DISTRICT
140302	CENTRE	GREGG TWP	PENNS VALLEY AREA S D	0.5	0.5	1.3	0	0	52	0	12000	0	29	29		CENTRE TAX COLLECTION DISTRICT
140303	CENTRE	HAINES TWP	PENNS VALLEY AREA S D	0.5	0.5	1.3	0	0	0	0	0	0	29			CENTRE TAX COLLECTION DISTRICT
140304	CENTRE	MILES TWP	PENNS VALLEY AREA S D	0.5	0.5	1.3	0	0	52	0	12000	0	29	54		CENTRE TAX COLLECTION DISTRICT
140305	CENTRE	MILLHEIM BORO	PENNS VALLEY AREA S D	0.5	0.5	1.3	0	0	52	0	12000	0	29	29		CENTRE TAX COLLECTION DISTRICT
140306	CENTRE	PENN TWP	PENNS VALLEY AREA S D	0.5	0.5	1.3	0	0	52	0	12000	0	29	29		CENTRE TAX COLLECTION DISTRICT
140307	CENTRE	POTTER TWP	PENNS VALLEY AREA S D	0.5	0.5	1.3	0	0	52	0	12000	0	29	54		CENTRE TAX COLLECTION DISTRICT
140401	CENTRE	BENNER TWP	STATE COLLEGE AREA S D	0.5	0.5	0.95	0	0	47	5	12000	0	29	29	30	CENTRE TAX COLLECTION DISTRICT
140402	CENTRE	COLLEGE TWP	STATE COLLEGE AREA S D	1	0.5	0.95	0	0	47	5	12000	0	29	54	30	CENTRE TAX COLLECTION DISTRICT
140403	CENTRE	FERGUSON TWP	STATE COLLEGE AREA S D	1	1.4	0.95	0	0	47	5	12000	0	29	54	30	CENTRE TAX COLLECTION DISTRICT
140404	CENTRE	HALFMOON TWP	STATE COLLEGE AREA S D	0.5	0.5	0.95	0	0	5	5	0	0	29	54	30	CENTRE TAX COLLECTION DISTRICT
140405	CENTRE	HARRIS TOWNSHIP	STATE COLLEGE AREA S D	1	0.5	0.95	0	0	47	5	12000	0	29	29	30	CENTRE TAX COLLECTION DISTRICT
140406	CENTRE	PATTON TWP	STATE COLLEGE AREA S D	1	0.5	0.95	0	0	47	5	12000	0	29	29	30	CENTRE TAX COLLECTION DISTRICT
140407	CENTRE	STATE COLLEGE BORO	STATE COLLEGE AREA S D	1	1.3	0.95	0	0	47	5	12000	0	29	29	30	CENTRE TAX COLLECTION DISTRICT
150101	CHESTER	AVONDALE BORO	AVON GROVE S D	1	1	0	0	0	0	0	0	0	2			CHESTER TAX COLLECTION DISTRICT
150102	CHESTER	FRANKLIN TWP	AVON GROVE S D	0.6	0.6	0	0	0	0	0	0	0	2			CHESTER TAX COLLECTION DISTRICT
150103	CHESTER	LONDON BRITAIN TWP	AVON GROVE S D	0	0	0	0	0	0	0	0	0	2			CHESTER TAX COLLECTION DISTRICT
150104	CHESTER	LONDON GROVE TWP	AVON GROVE S D	0.75	1	0	0	0	0	0	0	0	2			CHESTER TAX COLLECTION DISTRICT
150105	CHESTER	NEW LONDON TWP	AVON GROVE S D	0.5	0.5	0	10000	0	0	0	0	0	2			CHESTER TAX COLLECTION DISTRICT
150106	CHESTER	PENN TWP	AVON GROVE S D	0.75	0.75	0	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
150107	CHESTER	WEST GROVE BORO	AVON GROVE S D	1	1	0	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
150201	CHESTER	CALN TWP	COATESVILLE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	CHESTER TAX COLLECTION DISTRICT
150202	CHESTER	COATESVILLE CITY	COATESVILLE AREA S D	1	2	0.5	0	0	47	5	12000	0	2	2	2	CHESTER TAX COLLECTION DISTRICT
150203	CHESTER	EAST FALLOWFIELD TWP	COATESVILLE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	CHESTER TAX COLLECTION DISTRICT
150204	CHESTER	MODENA BORO	COATESVILLE AREA S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	CHESTER TAX COLLECTION DISTRICT
150205	CHESTER	SADSBURY TWP	COATESVILLE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	CHESTER TAX COLLECTION DISTRICT
150206	CHESTER	SOUTH COATESVILLE BORO	COATESVILLE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	CHESTER TAX COLLECTION DISTRICT
150207	CHESTER	VALLEY TWP	COATESVILLE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	CHESTER TAX COLLECTION DISTRICT
150208	CHESTER	WEST BRANDYWINE TWP	COATESVILLE AREA S D	1	0.625	0.5	0	0	47	5	12000	0	2	2	2	CHESTER TAX COLLECTION DISTRICT
150209	CHESTER	WEST CALN TWP	COATESVILLE AREA S D	1	0.5	0.5	0	0	0	5	0	0	2		2	CHESTER TAX COLLECTION DISTRICT
150301	CHESTER	DOWNINGTOWN BORO	DOWNINGTOWN AREA S D	1	0.5	0.5	0	0	47	5	12000	500	2	2	2	CHESTER TAX COLLECTION DISTRICT
150302	CHESTER	EAST BRANDYWINE TWP	DOWNINGTOWN AREA S D	1	0.625	0.5	0	0	42	10	12000	500	2	2	2	CHESTER TAX COLLECTION DISTRICT
150303	CHESTER	EAST CALN TWP	DOWNINGTOWN AREA S D	1	0.5	0.5	0	0	47	5	12000	500	2	2	2	CHESTER TAX COLLECTION DISTRICT
150304	CHESTER	UPPER UWCHLAN TWP	DOWNINGTOWN AREA S D	1	0.5	0.5	0	0	42	10	12000	500	2	2	2	CHESTER TAX COLLECTION DISTRICT
150305	CHESTER	UWCHLAN TWP	DOWNINGTOWN AREA S D	1	0.75	0.5	0	0	47	5	12000	500	2	2	2	CHESTER TAX COLLECTION DISTRICT
150306	CHESTER	WALLACE TWP	DOWNINGTOWN AREA S D	1	0.5	0.5	0	0	0	10	0	500	2		2	CHESTER TAX COLLECTION DISTRICT
150307	CHESTER	WEST BRADFORD TWP	DOWNINGTOWN AREA S D	1	0.75	0.5	0	0	0	10	0	500	2		2	CHESTER TAX COLLECTION DISTRICT
150308	CHESTER	WEST PIKELAND TWP	DOWNINGTOWN AREA S D	1	0.75	0.5	0	0	0	10	0	500	2		2	CHESTER TAX COLLECTION DISTRICT
150401	CHESTER	CHARLESTOWN TWP	GREAT VALLEY S D	0.5	1	0	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
150402	CHESTER	EAST WHITELAND TWP	GREAT VALLEY S D	0.75	0.8	0	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
150403	CHESTER	MALVERN BORO	GREAT VALLEY S D	1	1	0	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
150404	CHESTER	WILLISTOWN TWP	GREAT VALLEY S D	0.875	1	0	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
150501	CHESTER	EAST MARLBOROUGH TWP	KENNETT CONSOLIDATD S D	1	0.5	0.5	12000	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
150502	CHESTER	KENNETT SQUARE BORO	KENNETT CONSOLIDATD S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
150503	CHESTER	KENNETT TWP	KENNETT CONSOLIDATD S D	1	0.75	0.5	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
150504	CHESTER	NEW GARDEN TWP	KENNETT CONSOLIDATD S D	1	0.625	0.5	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
150601	CHESTER	EAST COVENTRY TWP	OWEN J ROBERTS S D	1	0.75	0.5	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
150602	CHESTER	EAST NANTMEAL TWP	OWEN J ROBERTS S D	1	0.75	0.5	0	0	0	0	0	0	2			CHESTER TAX COLLECTION DISTRICT
150603	CHESTER	EAST VINCENT TWP	OWEN J ROBERTS S D	0.5	0.8325	0.5	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
150604	CHESTER	NORTH COVENTRY TWP	OWEN J ROBERTS S D	1	0.75	0.5	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
150605	CHESTER	SOUTH COVENTRY TWP	OWEN J ROBERTS S D	0.5	0.5	0.5	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
150606	CHESTER	WARWICK TWP	OWEN J ROBERTS S D	0.5	0.75	0.5	0	0	0	0	0	0	2			CHESTER TAX COLLECTION DISTRICT
150607	CHESTER	WEST VINCENT TWP	OWEN J ROBERTS S D	0.5	0.75	0.5	0	0	0	0	0	0	2			CHESTER TAX COLLECTION DISTRICT
150701	CHESTER	EAST NOTTINGHAM TWP	OXFORD AREA S D	1	0.75	0.5	0	0	0	0	0	0	2			CHESTER TAX COLLECTION DISTRICT
150702	CHESTER	ELK TWP	OXFORD AREA S D	1	0.6	0.5	0	0	0	0	0	0	2			CHESTER TAX COLLECTION DISTRICT
150703	CHESTER	LOWER OXFORD TWP	OXFORD AREA S D	1	1	0.5	0	0	0	0	0	0	2			CHESTER TAX COLLECTION DISTRICT
150704	CHESTER	OXFORD BORO	OXFORD AREA S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
150705	CHESTER	UPPER OXFORD TWP	OXFORD AREA S D	1	1	0.5	0	0	0	0	0	0	2			CHESTER TAX COLLECTION DISTRICT
150706	CHESTER	WEST NOTTINGHAM TWP	OXFORD AREA S D	1	0.5	0.5	0	0	52	0	12000	0	2	0		CHESTER TAX COLLECTION DISTRICT
150801	CHESTER	EAST PIKELAND TWP	PHOENIXVILLE AREA S D	1	0.75	0.6	0	10000	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
150802	CHESTER	PHOENIXVILLE BORO	PHOENIXVILLE AREA S D	1	0.5	0.6	0	10000	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
150803	CHESTER	SCHUYLKILL TWP	PHOENIXVILLE AREA S D	1	0.75	0.6	0	10000	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
150901	CHESTER	EASTTOWN TWP	TREDYFFRIN-EASTTOWN S D	0.5	0.5	0	0	0	0	0	0	0	2			CHESTER TAX COLLECTION DISTRICT
150902	CHESTER	TREDYFFRIN TWP	TREDYFFRIN-EASTTOWN S D	0	0	0	0	0	52	0	12000	0	2	292		CHESTER TAX COLLECTION DISTRICT
151001	BERKS	CAERNARVON TWP	TWIN VALLEY S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
151002	BERKS	NEW MORGAN BORO	TWIN VALLEY S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
151003	BERKS	ROBESON TWP	TWIN VALLEY S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
151004	CHESTER	ELVERSON BORO	TWIN VALLEY S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
151005	CHESTER	HONEY BROOK BORO	TWIN VALLEY S D	0.5	0.5	0.5	0	0	0	0	0	0	2			CHESTER TAX COLLECTION DISTRICT
151006	CHESTER	HONEY BROOK TWP	TWIN VALLEY S D	0.5	1	0.5	0	0	0	0	0	0	2			CHESTER TAX COLLECTION DISTRICT
151007	CHESTER	WEST NANTMEAL TWP	TWIN VALLEY S D	1	0.5	0.5	0	0	0	0	0	0	2			CHESTER TAX COLLECTION DISTRICT
151101	CHESTER	BIRMINGHAM TWP	UNIONVILLE-CHADDS FORD	0	0	0	0	0	52	0	12000	0	2	0		CHESTER TAX COLLECTION DISTRICT
151102	CHESTER	EAST MARLBOROUGH TWP	UNIONVILLE-CHADDS FORD	1	1	0	12000	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
151103	CHESTER	NEWLIN TWP	UNIONVILLE-CHADDS FORD	0	0.6	0	0	0	0	0	0	0	2			CHESTER TAX COLLECTION DISTRICT
151104	CHESTER	PENNSBURY TWP	UNIONVILLE-CHADDS FORD	1	0.312	0	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
151105	CHESTER	POCOPSON TWP	UNIONVILLE-CHADDS FORD	0.5	0.5	0	12000	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
151106	CHESTER	WEST MARLBOROUGH TWP	UNIONVILLE-CHADDS FORD	0.75	0.75	0	0	0	0	0	0	0	2			CHESTER TAX COLLECTION DISTRICT
151107	DELAWARE	CHADDS FORD TWP	UNIONVILLE-CHADDS FORD	0	0	0	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
151201	CHESTER	EAST BRADFORD TWP	WEST CHESTER AREA S D	1	0.75	0.5	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
151202	CHESTER	EAST GOSHEN TWP	WEST CHESTER AREA S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
151203	CHESTER	THORNBURY TWP	WEST CHESTER AREA S D	0.5	0.5	0.5	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
151204	CHESTER	WEST CHESTER BORO	WEST CHESTER AREA S D	1	0.75	0.5	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
151205	CHESTER	WEST GOSHEN TWP	WEST CHESTER AREA S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
151206	CHESTER	WEST WHITELAND TWP	WEST CHESTER AREA S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
151207	CHESTER	WESTTOWN TWP	WEST CHESTER AREA S D	1	0.58	0.5	0	0	52	0	12000	0	2	2		CHESTER TAX COLLECTION DISTRICT
151208	DELAWARE	THORNBURY TWP	WEST CHESTER AREA S D	1	0.5	0.5	0	0	0	0	0	0	2			CHESTER TAX COLLECTION DISTRICT
160101	ARMSTRONG	HOVEY TWP	ALLEG.-CLARION VALLEY SD	0	0.5	0.5	0	0	0	0	0	0	2			CLARION TAX COLLECTION DISTRICT
160102	ARMSTRONG	PARKER CITY	ALLEG.-CLARION VALLEY SD	1	0.5	0.5	0	0	52	0	12000	0	2	227		CLARION TAX COLLECTION DISTRICT
160103	BUTLER	ALLEGHENY TWP	ALLEG.-CLARION VALLEY SD	0	0.5	0.5	0	0	52	0	12000	0	2	7		CLARION TAX COLLECTION DISTRICT
160104	CLARION	FOXBURG BORO	ALLEG.-CLARION VALLEY SD	1	0.5	0.5	0	0	10	0	0	0	2	2		CLARION TAX COLLECTION DISTRICT
160105	CLARION	PERRY TWP	ALLEG.-CLARION VALLEY SD	0	0.5	0.5	0	0	0	0	0	0	2			CLARION TAX COLLECTION DISTRICT
160106	CLARION	RICHLAND TWP	ALLEG.-CLARION VALLEY SD	0.5	0.5	0.5	0	0	10	0	0	0	2	250		CLARION TAX COLLECTION DISTRICT
160107	CLARION	ST PETERSBURG BORO	ALLEG.-CLARION VALLEY SD	0.5	0.5	0.5	0	0	0	0	0	0	2			CLARION TAX COLLECTION DISTRICT
160108	VENANGO	EMLENTON BORO	ALLEG.-CLARION VALLEY SD	0	0.5	0.5	0	0	52	0	12000	0	2	99		CLARION TAX COLLECTION DISTRICT
160109	VENANGO	RICHLAND TWP	ALLEG.-CLARION VALLEY SD	0	0.5	0.5	0	0	0	0	0	0	2			CLARION TAX COLLECTION DISTRICT
160110	VENANGO	SCRUBGRASS TWP	ALLEG.-CLARION VALLEY SD	0	0.5	0.5	0	0	52	0	12000	0	2	2		CLARION TAX COLLECTION DISTRICT
160201	CLARION	CLARION BORO	CLARION AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	CLARION TAX COLLECTION DISTRICT
160202	CLARION	HIGHLAND TWP	CLARION AREA S D	0	0.5	0.5	0	0	0	10	0	0	2		2	CLARION TAX COLLECTION DISTRICT
160203	CLARION	MONROE TWP	CLARION AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	CLARION TAX COLLECTION DISTRICT
160204	CLARION	PAINT TWP	CLARION AREA S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	CLARION TAX COLLECTION DISTRICT
160301	CLARION	CLARION TWP	CLARION-LIMESTONE A S D	0	0.5	0.5	0	0	42	10	12000	10000	2	2	2	CLARION TAX COLLECTION DISTRICT
160302	CLARION	LIMESTONE TWP	CLARION-LIMESTONE A S D	1	0.5	0.5	0	0	42	10	12000	10000	2	2	2	CLARION TAX COLLECTION DISTRICT
160303	CLARION	MILLCREEK TWP	CLARION-LIMESTONE A S D	0	0.5	0.5	0	0	0	10	0	10000	2		2	CLARION TAX COLLECTION DISTRICT
160304	CLARION	STRATTANVILLE BORO	CLARION-LIMESTONE A S D	0	0.5	0.5	0	0	42	10	12000	10000	2	2	2	CLARION TAX COLLECTION DISTRICT
160305	JEFFERSON	CORSICA BORO	CLARION-LIMESTONE A S D	0	0.5	0.5	0	0	42	10	12000	10000	2	2	2	CLARION TAX COLLECTION DISTRICT
160306	JEFFERSON	UNION TWP	CLARION-LIMESTONE A S D	0	0.5	0.5	0	0	0	10	0	10000	2		2	CLARION TAX COLLECTION DISTRICT
160401	CLARION	ASHLAND TWP	KEYSTONE S D	0	0.5	0.5	0	0	10	0	0	0	2	2		CLARION TAX COLLECTION DISTRICT
160402	CLARION	BEAVER TWP	KEYSTONE S D	0.5	0.5	0.5	0	0	52	0	12000	0	2	2		CLARION TAX COLLECTION DISTRICT
160403	CLARION	CALLENSBURG BORO	KEYSTONE S D	0	0.5	0.5	0	0	0	0	0	0	2			CLARION TAX COLLECTION DISTRICT
160404	CLARION	ELK TWP	KEYSTONE S D	1	0.5	0.5	0	0	0	0	0	0	2			CLARION TAX COLLECTION DISTRICT
160405	CLARION	KNOX BORO	KEYSTONE S D	0.5	0.5	0.5	0	0	52	0	12000	0	2	2		CLARION TAX COLLECTION DISTRICT
160406	CLARION	LICKING TWP	KEYSTONE S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		CLARION TAX COLLECTION DISTRICT
160407	CLARION	SALEM TWP	KEYSTONE S D	1	0.5	0.5	0	0	0	0	0	0	2			CLARION TAX COLLECTION DISTRICT
160408	CLARION	SHIPPENVILLE BORO	KEYSTONE S D	0	0.5	0.5	0	0	0	0	0	0	2			CLARION TAX COLLECTION DISTRICT
160501	CLARION	FARMINGTON TWP	NORTH CLARION CO S D	0	0.5	0.5	0	0	0	0	0	0	2			CLARION TAX COLLECTION DISTRICT
160502	CLARION	KNOX TWP	NORTH CLARION CO S D	0	0.5	0.5	0	0	0	0	0	0	2			CLARION TAX COLLECTION DISTRICT
160503	CLARION	WASHINGTON TWP	NORTH CLARION CO S D	0	0.5	0.5	0	0	0	0	0	0	2			CLARION TAX COLLECTION DISTRICT
160601	ARMSTRONG	MADISON TWP	REDBANK VALLEY S D	0	0.5	0.5	0	0	0	0	0	0	2			CLARION TAX COLLECTION DISTRICT
160602	ARMSTRONG	MAHONING TWP	REDBANK VALLEY S D	1	0.5	0.5	0	0	10	0	0	0	2	2		CLARION TAX COLLECTION DISTRICT
160603	ARMSTRONG	REDBANK TWP	REDBANK VALLEY S D	0	0.5	0.5	0	0	10	0	0	0	2	2		CLARION TAX COLLECTION DISTRICT
160604	ARMSTRONG	SOUTH BETHLEHEM BORO	REDBANK VALLEY S D	0	0.5	0.5	0	0	0	0	0	0	2			CLARION TAX COLLECTION DISTRICT
160605	CLARION	HAWTHORN BORO	REDBANK VALLEY S D	0	0.5	0.5	0	0	45	0	12000	0	2	2		CLARION TAX COLLECTION DISTRICT
160606	CLARION	MONROE TWP	REDBANK VALLEY S D	1	0.5	0.5	0	0	47	0	12000	0	2	2		CLARION TAX COLLECTION DISTRICT
160607	CLARION	NEW BETHLEHEM BORO	REDBANK VALLEY S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		CLARION TAX COLLECTION DISTRICT
160608	CLARION	PORTER TWP	REDBANK VALLEY S D	0	0.5	0.5	0	0	0	0	0	0	2			CLARION TAX COLLECTION DISTRICT
160609	CLARION	REDBANK TWP	REDBANK VALLEY S D	0	0.5	0.5	0	0	10	0	0	0	2	2		CLARION TAX COLLECTION DISTRICT
160701	CLARION	MADISON TWP	UNION S D	1	0.5	0.5	12000	0	5	5	0	0	2	2	2	CLARION TAX COLLECTION DISTRICT
160702	CLARION	PINEY TWP	UNION S D	0	0.5	0.5	0	0	42	10	12000	0	2	2	2	CLARION TAX COLLECTION DISTRICT
160703	CLARION	RIMERSBURG BORO	UNION S D	0	0.5	0.5	0	0	0	10	0	0	2		2	CLARION TAX COLLECTION DISTRICT
160704	CLARION	SLIGO BORO	UNION S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	CLARION TAX COLLECTION DISTRICT
160705	CLARION	TOBY TWP	UNION S D	0	0.5	0.5	0	0	0	10	0	0	2		2	CLARION TAX COLLECTION DISTRICT
170101	CLEARFIELD	BRADFORD TWP	CLEARFIELD AREA S D	1	0.5	0.5	0	0	47	5	12000	1000	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170102	CLEARFIELD	CLEARFIELD BORO	CLEARFIELD AREA S D	0.5	0.5	0.5	0	0	47	5	12000	1000	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170103	CLEARFIELD	COVINGTON TWP	CLEARFIELD AREA S D	0.5	0.5	0.5	0	0	5	5	1000	1000	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170104	CLEARFIELD	GIRARD TWP	CLEARFIELD AREA S D	1	0.5	0.5	0	0	5	5	0	1000	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170105	CLEARFIELD	GOSHEN TWP	CLEARFIELD AREA S D	0.5	0.5	0.5	0	0	5	5	0	1000	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170106	CLEARFIELD	KNOX TWP	CLEARFIELD AREA S D	0.5	0.5	0.5	0	0	0	10	0	1000	2		2	CLEARFIELD TAX COLLECTION DISTRICT
170107	CLEARFIELD	LAWRENCE TWP	CLEARFIELD AREA S D	1	0.5	0.5	0	0	47	5	12000	1000	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170108	CLEARFIELD	PINE TWP	CLEARFIELD AREA S D	0.5	0.5	0.5	0	0	0	10	0	1000	2		2	CLEARFIELD TAX COLLECTION DISTRICT
170201	CLEARFIELD	CURWENSVILLE BORO	CURWENSVILLE AREA S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		CLEARFIELD TAX COLLECTION DISTRICT
170202	CLEARFIELD	FERGUSON TWP	CURWENSVILLE AREA S D	1	0.5	0.5	0	0	0	0	0	0	2			CLEARFIELD TAX COLLECTION DISTRICT
170203	CLEARFIELD	GRAMPIAN BORO	CURWENSVILLE AREA S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		CLEARFIELD TAX COLLECTION DISTRICT
170204	CLEARFIELD	GREENWOOD TWP	CURWENSVILLE AREA S D	0.5	0.5	0.5	0	0	0	0	0	0	2			CLEARFIELD TAX COLLECTION DISTRICT
170206	CLEARFIELD	PENN TWP	CURWENSVILLE AREA S D	0.5	0.5	0.5	0	0	10	0	0	0	2	2		CLEARFIELD TAX COLLECTION DISTRICT
170207	CLEARFIELD	PIKE TWP	CURWENSVILLE AREA S D	0.5	0.5	0.5	0	0	0	0	0	0	2			CLEARFIELD TAX COLLECTION DISTRICT
170301	CLEARFIELD	BLOOM TWP	DUBOIS AREA S D	1	0.5	0.5	0	0	5	5	0	12000	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170302	CLEARFIELD	BRADY TWP	DUBOIS AREA S D	1	0.5	0.5	0	0	5	5	0	12000	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170303	CLEARFIELD	DUBOIS CITY	DUBOIS AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170304	CLEARFIELD	HUSTON TWP	DUBOIS AREA S D	0	0.5	0.5	0	0	5	5	0	12000	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170306	CLEARFIELD	TROUTVILLE BORO	DUBOIS AREA S D	1	0.5	0.5	0	0	0	5	0	12000	2		2	CLEARFIELD TAX COLLECTION DISTRICT
170307	CLEARFIELD	UNION TWP	DUBOIS AREA S D	0.5	0.5	0.5	0	0	5	5	0	12000	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170308	JEFFERSON	FALLS CREEK BORO	DUBOIS AREA S D	0.5	0.5	0.5	0	0	47	5	12000	12000	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170309	JEFFERSON	REYNOLDSVILLE BORO	DUBOIS AREA S D	0	0.5	0.5	0	0	47	5	12000	12000	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170310	JEFFERSON	SYKESVILLE BORO	DUBOIS AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170311	JEFFERSON	WINSLOW TWP	DUBOIS AREA S D	1	0.5	0.5	0	0	5	5	0	12000	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170401	CAMBRIA	READE TWP	GLENDALE S D	0.5	0.5	0.5	0	0	5	5	0	0	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170402	CAMBRIA	WHITE TWP	GLENDALE S D	0	0.5	0.5	0	0	5	5	0	0	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170403	CLEARFIELD	BECCARIA TWP	GLENDALE S D	1	0.5	0.5	0	0	5	5	0	0	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170404	CLEARFIELD	COALPORT BORO	GLENDALE S D	0.5	0.5	0.5	0	0	5	5	0	0	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170405	CLEARFIELD	IRVONA BORO	GLENDALE S D	0	0.5	0.5	0	0	5	5	0	0	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170501	CLEARFIELD	BURNSIDE TWP	HARMONY AREA S D	0.5	0.5	0.5	0	0	42	10	12000	0	2	2	2	CLEARFIELD TAX COLLECTION DISTRICT
170502	CLEARFIELD	CHEST TWP	HARMONY AREA S D	0	0.5	0.5	0	0	0	10	0	0	2		2	CLEARFIELD TAX COLLECTION DISTRICT
170503	CLEARFIELD	WESTOVER BORO	HARMONY AREA S D	1	0.5	0.5	0	0	0	10	0	0	2		2	CLEARFIELD TAX COLLECTION DISTRICT
170504	INDIANA	CHERRY TREE BORO	HARMONY AREA S D	0.5	0.5	0.5	0	0	0	10	0	0	2		2	CLEARFIELD TAX COLLECTION DISTRICT
170601	CLEARFIELD	BIGLER TWP	MOSHANNON VALLEY S D	1	0.5	0.5	0	0	52	0	12000	0	2	0		CLEARFIELD TAX COLLECTION DISTRICT
170602	CLEARFIELD	BRISBIN BORO	MOSHANNON VALLEY S D	0.5	0.5	0.5	10000	0	0	0	0	0	2			CLEARFIELD TAX COLLECTION DISTRICT
170603	CLEARFIELD	GLEN HOPE BORO	MOSHANNON VALLEY S D	0.5	0.5	0.5	0	0	52	0	12000	0	2	2		CLEARFIELD TAX COLLECTION DISTRICT
170604	CLEARFIELD	GULICH TWP	MOSHANNON VALLEY S D	0.5	0.5	0.5	0	0	0	0	0	0	2			CLEARFIELD TAX COLLECTION DISTRICT
170605	CLEARFIELD	HOUTZDALE BORO	MOSHANNON VALLEY S D	0.5	0.5	0.5	0	0	0	0	0	0	2			CLEARFIELD TAX COLLECTION DISTRICT
170606	CLEARFIELD	JORDAN TWP	MOSHANNON VALLEY S D	0	0.5	0.5	0	0	0	0	0	0	2			CLEARFIELD TAX COLLECTION DISTRICT
170607	CLEARFIELD	RAMEY BORO	MOSHANNON VALLEY S D	0	0.5	0.5	0	0	0	0	0	0	2			CLEARFIELD TAX COLLECTION DISTRICT
170608	CLEARFIELD	WOODWARD TWP	MOSHANNON VALLEY S D	0.5	0.5	0.5	10000	0	52	0	12000	0	2	2		CLEARFIELD TAX COLLECTION DISTRICT
170701	CENTRE	PHILIPSBURG BORO	PHILIPSBURG-OSCEOLA ASD	1	0.5	0.5	0	0	52	0	12000	0	2	2		CLEARFIELD TAX COLLECTION DISTRICT
170702	CENTRE	RUSH TWP	PHILIPSBURG-OSCEOLA ASD	0	0.5	0.5	0	0	0	0	0	0	2			CLEARFIELD TAX COLLECTION DISTRICT
170703	CLEARFIELD	BOGGS TWP	PHILIPSBURG-OSCEOLA ASD	0.5	0.5	0.5	0	0	0	0	0	0	2			CLEARFIELD TAX COLLECTION DISTRICT
170704	CLEARFIELD	CHESTER HILL BORO	PHILIPSBURG-OSCEOLA ASD	0	0.5	0.5	0	0	52	0	12000	0	2	2		CLEARFIELD TAX COLLECTION DISTRICT
170705	CLEARFIELD	DECATUR TWP	PHILIPSBURG-OSCEOLA ASD	1	0.5	0.5	0	0	52	0	12000	0	2	2		CLEARFIELD TAX COLLECTION DISTRICT
170706	CLEARFIELD	OSCEOLA MILLS BOROUGH	PHILIPSBURG-OSCEOLA ASD	0.5	0.5	0.5	0	0	52	0	12000	0	2	2		CLEARFIELD TAX COLLECTION DISTRICT
170707	CLEARFIELD	WALLACETON BORO	PHILIPSBURG-OSCEOLA ASD	0.5	0.5	0.5	0	0	10	0	0	0	2	313		CLEARFIELD TAX COLLECTION DISTRICT
170801	CLEARFIELD	COOPER TWP	WEST BRANCH AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	2	68	69	CLEARFIELD TAX COLLECTION DISTRICT
170802	CLEARFIELD	GRAHAM TWP	WEST BRANCH AREA S D	0	0.5	0.5	0	0	5	5	0	0	2	129	130	CLEARFIELD TAX COLLECTION DISTRICT
170803	CLEARFIELD	KARTHAUS TWP	WEST BRANCH AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	2	149	150	CLEARFIELD TAX COLLECTION DISTRICT
170804	CLEARFIELD	MORRIS TWP	WEST BRANCH AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	199	200	CLEARFIELD TAX COLLECTION DISTRICT
170805	CLINTON	WEST KEATING TWP	WEST BRANCH AREA S D	1	0.5	0.5	0	0	0	10	0	0	2		2	CLEARFIELD TAX COLLECTION DISTRICT
180101	CENTRE	CURTIN TWP	KEYSTONE CENTRAL S D	0.5	0.5	1	0	0	0	10	0	12000	0		0	CLINTON TAX COLLECTION DISTRICT
180102	CENTRE	LIBERTY TWP	KEYSTONE CENTRAL S D	0	0.5	1	0	0	47	5	12000	12000	0	0	0	CLINTON TAX COLLECTION DISTRICT
180103	CLINTON	ALLISON TWP	KEYSTONE CENTRAL S D	0.5	0.5	1	0	0	0	10	0	12000	0		0	CLINTON TAX COLLECTION DISTRICT
180104	CLINTON	BALD EAGLE TWP	KEYSTONE CENTRAL S D	0.5	0.5	1	0	0	47	5	12000	12000	0	23	0	CLINTON TAX COLLECTION DISTRICT
180105	CLINTON	BEECH CREEK BORO	KEYSTONE CENTRAL S D	0.5	0.5	1	0	0	5	5	0	12000	0	0	0	CLINTON TAX COLLECTION DISTRICT
180106	CLINTON	BEECH CREEK TWP	KEYSTONE CENTRAL S D	0.5	0.5	1	0	0	5	5	0	12000	0	0	0	CLINTON TAX COLLECTION DISTRICT
180107	CLINTON	CASTANEA TWP	KEYSTONE CENTRAL S D	0.5	0.5	1	0	0	47	5	12000	12000	0	0	0	CLINTON TAX COLLECTION DISTRICT
180108	CLINTON	CHAPMAN TWP	KEYSTONE CENTRAL S D	0.5	0.5	1	0	0	47	5	12000	12000	0	0	0	CLINTON TAX COLLECTION DISTRICT
180109	CLINTON	COLEBROOK TWP	KEYSTONE CENTRAL S D	0.5	0.5	1	0	0	0	10	0	12000	0		0	CLINTON TAX COLLECTION DISTRICT
180110	CLINTON	DUNNSTABLE TWP	KEYSTONE CENTRAL S D	0.5	0.5	1	0	0	47	5	12000	12000	0	0	0	CLINTON TAX COLLECTION DISTRICT
180112	CLINTON	FLEMINGTON BORO	KEYSTONE CENTRAL S D	1	0.5	1	0	0	47	5	12000	12000	0	0	0	CLINTON TAX COLLECTION DISTRICT
180113	CLINTON	GALLAGHER TWP	KEYSTONE CENTRAL S D	0.5	0.5	1	0	0	0	10	0	12000	0		0	CLINTON TAX COLLECTION DISTRICT
180114	CLINTON	GREENE TWP	KEYSTONE CENTRAL S D	0	0.5	1	0	0	5	5	0	12000	0	0	0	CLINTON TAX COLLECTION DISTRICT
180115	CLINTON	GRUGAN TWP	KEYSTONE CENTRAL S D	0.5	0.5	1	0	0	0	10	0	12000	0		0	CLINTON TAX COLLECTION DISTRICT
180116	CLINTON	LAMAR TWP	KEYSTONE CENTRAL S D	0.5	0.5	1	0	0	47	5	12000	12000	0	0	0	CLINTON TAX COLLECTION DISTRICT
180117	CLINTON	LEIDY TWP	KEYSTONE CENTRAL S D	1	0.5	1	0	0	47	5	12000	12000	0	157	0	CLINTON TAX COLLECTION DISTRICT
180118	CLINTON	LOCK HAVEN CITY	KEYSTONE CENTRAL S D	0.5	0.5	1	0	0	47	5	12000	12000	0	0	0	CLINTON TAX COLLECTION DISTRICT
180119	CLINTON	LOGAN TWP	KEYSTONE CENTRAL S D	0.5	0.5	1	0	0	0	10	0	12000	0		0	CLINTON TAX COLLECTION DISTRICT
180120	CLINTON	LOGANTON BORO	KEYSTONE CENTRAL S D	0.5	0.5	1	0	0	5	5	0	12000	0	0	0	CLINTON TAX COLLECTION DISTRICT
180121	CLINTON	MILL HALL BORO	KEYSTONE CENTRAL S D	0.5	0.5	1	0	0	25	5	12000	12000	0	0	0	CLINTON TAX COLLECTION DISTRICT
180122	CLINTON	NOYES TWP	KEYSTONE CENTRAL S D	0.5	0.5	1	0	0	47	5	12000	12000	0	0	0	CLINTON TAX COLLECTION DISTRICT
180123	CLINTON	PINE CREEK TWP	KEYSTONE CENTRAL S D	0.5	0.5	1	0	0	35	5	12000	12000	0	239	0	CLINTON TAX COLLECTION DISTRICT
180124	CLINTON	PORTER TWP	KEYSTONE CENTRAL S D	0.5	0.5	1	0	0	35	5	12000	12000	0	0	0	CLINTON TAX COLLECTION DISTRICT
180125	CLINTON	RENOVO BORO	KEYSTONE CENTRAL S D	1	0.5	1	0	0	47	5	12000	12000	0	0	0	CLINTON TAX COLLECTION DISTRICT
180126	CLINTON	SOUTH RENOVO BORO	KEYSTONE CENTRAL S D	1	0.5	1	0	0	47	5	12000	12000	0	0	0	CLINTON TAX COLLECTION DISTRICT
180127	CLINTON	WAYNE TWP	KEYSTONE CENTRAL S D	0.5	0.5	1	0	0	47	5	16000	12000	0	320	321	CLINTON TAX COLLECTION DISTRICT
180128	CLINTON	WOODWARD TWP	KEYSTONE CENTRAL S D	0	0.5	1	0	0	5	5	0	12000	0	0	0	CLINTON TAX COLLECTION DISTRICT
180129	POTTER	STEWARDSON TWP	KEYSTONE CENTRAL S D	0	0.5	1	0	0	0	10	0	12000	0		0	CLINTON TAX COLLECTION DISTRICT
190101	COLUMBIA	BENTON BORO	BENTON AREA S D	1	0.5	1.1	0	0	52	0	12000	0	0	0		COLUMBIA TAX COLLECTION DISTRICT
190102	COLUMBIA	BENTON TWP	BENTON AREA S D	1	0.5	1.1	0	0	0	0	0	0	0			COLUMBIA TAX COLLECTION DISTRICT
190103	COLUMBIA	FISHING CREEK TWP	BENTON AREA S D	1	0.5	1.1	0	0	0	0	0	0	0			COLUMBIA TAX COLLECTION DISTRICT
190104	COLUMBIA	JACKSON TWP	BENTON AREA S D	1	0.5	1.1	0	0	0	0	0	0	0			COLUMBIA TAX COLLECTION DISTRICT
190105	COLUMBIA	STILLWATER BORO	BENTON AREA S D	0	0.5	1.1	0	0	10	0	0	0	0	0		COLUMBIA TAX COLLECTION DISTRICT
190106	COLUMBIA	SUGARLOAF TWP	BENTON AREA S D	0	0.5	1.1	0	0	52	0	12000	0	0	0		COLUMBIA TAX COLLECTION DISTRICT
190201	COLUMBIA	BERWICK BORO	BERWICK AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	COLUMBIA TAX COLLECTION DISTRICT
190202	COLUMBIA	BRIAR CREEK BORO	BERWICK AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	COLUMBIA TAX COLLECTION DISTRICT
190203	COLUMBIA	BRIAR CREEK TWP	BERWICK AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	COLUMBIA TAX COLLECTION DISTRICT
190204	LUZERNE	HOLLENBACK TWP	BERWICK AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	COLUMBIA TAX COLLECTION DISTRICT
190205	LUZERNE	NESCOPECK BORO	BERWICK AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	COLUMBIA TAX COLLECTION DISTRICT
190206	LUZERNE	NESCOPECK TWP	BERWICK AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	COLUMBIA TAX COLLECTION DISTRICT
190207	LUZERNE	SALEM TWP	BERWICK AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	COLUMBIA TAX COLLECTION DISTRICT
190301	COLUMBIA	BEAVER TWP	BLOOMSBURG AREA S D	1	0.5	1.06	0	0	0	10	0	0	0		0	COLUMBIA TAX COLLECTION DISTRICT
190302	COLUMBIA	BLOOMSBURG TOWN	BLOOMSBURG AREA S D	1	0.5	1.06	0	0	47	5	12000	0	0	0	0	COLUMBIA TAX COLLECTION DISTRICT
190303	COLUMBIA	CATAWISSA TWP	BLOOMSBURG AREA S D	1	0.5	1.06	0	0	0	10	0	0	0		0	COLUMBIA TAX COLLECTION DISTRICT
190304	COLUMBIA	HEMLOCK TWP	BLOOMSBURG AREA S D	0.5	0.5	1.06	0	0	47	5	12000	0	0	0	0	COLUMBIA TAX COLLECTION DISTRICT
190305	COLUMBIA	MAIN TWP	BLOOMSBURG AREA S D	1	0.5	1.06	0	0	0	10	0	0	0		0	COLUMBIA TAX COLLECTION DISTRICT
190306	COLUMBIA	MONTOUR TWP	BLOOMSBURG AREA S D	1	0.5	1.06	0	0	47	5	12000	0	0	0	0	COLUMBIA TAX COLLECTION DISTRICT
190401	COLUMBIA	MIFFLIN TWP	CENTRAL COLUMBIA S D	1	0.5	1.05	0	0	0	0	0	0	0			COLUMBIA TAX COLLECTION DISTRICT
190402	COLUMBIA	MT PLEASANT TWP	CENTRAL COLUMBIA S D	1	0.5	1.05	0	0	0	0	0	0	0			COLUMBIA TAX COLLECTION DISTRICT
190403	COLUMBIA	NORTH CENTRE TWP	CENTRAL COLUMBIA S D	1	0.5	1.05	0	0	0	0	0	0	0			COLUMBIA TAX COLLECTION DISTRICT
190404	COLUMBIA	ORANGE TWP	CENTRAL COLUMBIA S D	1	0.5	1.05	0	0	0	0	0	0	0			COLUMBIA TAX COLLECTION DISTRICT
190405	COLUMBIA	ORANGEVILLE BORO	CENTRAL COLUMBIA S D	1	0.5	1.05	0	0	52	0	12000	0	0	0		COLUMBIA TAX COLLECTION DISTRICT
190406	COLUMBIA	SCOTT TWP	CENTRAL COLUMBIA S D	1	0.5	1.05	0	0	52	0	12000	0	0	243		COLUMBIA TAX COLLECTION DISTRICT
190407	COLUMBIA	SOUTH CENTRE TWP	CENTRAL COLUMBIA S D	1	0.5	1.05	0	0	52	0	12000	0	0	0		COLUMBIA TAX COLLECTION DISTRICT
190501	COLUMBIA	GREENWOOD TWP	MILLVILLE AREA S D	1	0.5	1.2	0	0	0	0	0	0	0			COLUMBIA TAX COLLECTION DISTRICT
190502	COLUMBIA	MADISON TWP	MILLVILLE AREA S D	0.5	0.5	1.2	0	0	0	0	0	0	0			COLUMBIA TAX COLLECTION DISTRICT
190503	COLUMBIA	MILLVILLE BORO	MILLVILLE AREA S D	1	0.5	1.2	0	0	52	0	12000	0	0	0		COLUMBIA TAX COLLECTION DISTRICT
190504	COLUMBIA	PINE TWP	MILLVILLE AREA S D	0.5	0.5	1.2	0	0	0	0	0	0	0			COLUMBIA TAX COLLECTION DISTRICT
190601	COLUMBIA	CATAWISSA BORO	SOUTHERN COLUMBIA A S D	1	0.5	1.5	0	0	10	0	0	0	0	0		COLUMBIA TAX COLLECTION DISTRICT
190602	COLUMBIA	CATAWISSA TWP	SOUTHERN COLUMBIA A S D	1	0.5	1.5	0	0	0	0	0	0	0			COLUMBIA TAX COLLECTION DISTRICT
190603	COLUMBIA	CLEVELAND TWP	SOUTHERN COLUMBIA A S D	1	0.5	1.5	0	0	0	0	0	0	0			COLUMBIA TAX COLLECTION DISTRICT
190604	COLUMBIA	FRANKLIN TWP	SOUTHERN COLUMBIA A S D	1	0.5	1.5	0	0	52	0	12000	0	0	0		COLUMBIA TAX COLLECTION DISTRICT
190605	COLUMBIA	LOCUST TWP	SOUTHERN COLUMBIA A S D	1	0.5	1.5	0	0	0	0	0	0	0			COLUMBIA TAX COLLECTION DISTRICT
190606	COLUMBIA	ROARING CREEK TWP	SOUTHERN COLUMBIA A S D	0.5	0.5	1.5	0	0	0	0	0	0	0			COLUMBIA TAX COLLECTION DISTRICT
190607	NORTHUMBERLAND	RALPHO TWP	SOUTHERN COLUMBIA A S D	1	0.5	1.5	0	0	52	0	12000	0	0	0		COLUMBIA TAX COLLECTION DISTRICT
200101	CRAWFORD	BEAVER TWP	CONNEAUT S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200102	CRAWFORD	CONNEAUT LAKE BORO	CONNEAUT S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		CRAWFORD TAX COLLECTION DISTRICT
200103	CRAWFORD	CONNEAUT TWP	CONNEAUT S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200104	CRAWFORD	CONNEAUTVILLE BORO	CONNEAUT S D	1	0.5	0.5	0	0	52	0	12000	0	0	63		CRAWFORD TAX COLLECTION DISTRICT
200105	CRAWFORD	EAST FALLOWFIELD TWP	CONNEAUT S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200106	CRAWFORD	GREENWOOD TWP	CONNEAUT S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		CRAWFORD TAX COLLECTION DISTRICT
200107	CRAWFORD	LINESVILLE BORO	CONNEAUT S D	1	0.5	0.5	0	0	52	0	12000	0	0	163		CRAWFORD TAX COLLECTION DISTRICT
200108	CRAWFORD	NORTH SHENANGO TWP	CONNEAUT S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200109	CRAWFORD	PINE TWP	CONNEAUT S D	1	0.5	0.5	0	0	52	0	12000	0	0	240		CRAWFORD TAX COLLECTION DISTRICT
200110	CRAWFORD	SADSBURY TWP	CONNEAUT S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		CRAWFORD TAX COLLECTION DISTRICT
200111	CRAWFORD	SPRING TWP	CONNEAUT S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200112	CRAWFORD	SPRINGBORO BORO	CONNEAUT S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200113	CRAWFORD	SUMMERHILL TWP	CONNEAUT S D	1	0.5	0.5	0	0	10	0	0	0	0	0		CRAWFORD TAX COLLECTION DISTRICT
200114	CRAWFORD	SUMMIT TWP	CONNEAUT S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200115	CRAWFORD	WEST FALLOWFIELD TWP	CONNEAUT S D	1	0.5	0.5	0	0	10	0	0	0	0	0		CRAWFORD TAX COLLECTION DISTRICT
200201	CRAWFORD	COCHRANTON BORO	CRAWFORD CENTRAL S D	1	0.5	0.5	0	0	52	0	12000	0	0	59		CRAWFORD TAX COLLECTION DISTRICT
200202	CRAWFORD	EAST FAIRFIELD TWP	CRAWFORD CENTRAL S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200203	CRAWFORD	FAIRFIELD TWP	CRAWFORD CENTRAL S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200204	CRAWFORD	MEADVILLE CITY	CRAWFORD CENTRAL S D	1	0.5	0.5	0	0	52	0	12000	0	0	188		CRAWFORD TAX COLLECTION DISTRICT
200205	CRAWFORD	UNION TWP	CRAWFORD CENTRAL S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200206	CRAWFORD	VERNON TWP	CRAWFORD CENTRAL S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		CRAWFORD TAX COLLECTION DISTRICT
200207	CRAWFORD	WAYNE TWP	CRAWFORD CENTRAL S D	0	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200208	CRAWFORD	WEST MEAD TWP	CRAWFORD CENTRAL S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		CRAWFORD TAX COLLECTION DISTRICT
200209	MERCER	FRENCH CREEK TWP	CRAWFORD CENTRAL S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200301	CRAWFORD	SOUTH SHENANGO TWP	JAMESTOWN AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200302	CRAWFORD	WEST SHENANGO TWP	JAMESTOWN AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200303	MERCER	GREENE TWP	JAMESTOWN AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		CRAWFORD TAX COLLECTION DISTRICT
200304	MERCER	JAMESTOWN BORO	JAMESTOWN AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	145		CRAWFORD TAX COLLECTION DISTRICT
200401	CRAWFORD	ATHENS TWP	PENNCREST S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200402	CRAWFORD	BLOOMING VALLEY BORO	PENNCREST S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		CRAWFORD TAX COLLECTION DISTRICT
200403	CRAWFORD	CAMBRIDGE SPRINGS BORO	PENNCREST S D	1	1.4	0.5	0	0	52	0	12000	0	0	46		CRAWFORD TAX COLLECTION DISTRICT
200404	CRAWFORD	CAMBRIDGE TWP	PENNCREST S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200405	CRAWFORD	CUSSEWAGO TWP	PENNCREST S D	1	0.5	0.5	0	0	52	0	12000	0	0	73		CRAWFORD TAX COLLECTION DISTRICT
200406	CRAWFORD	EAST MEAD TWP	PENNCREST S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200407	CRAWFORD	HAYFIELD TWP	PENNCREST S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		CRAWFORD TAX COLLECTION DISTRICT
200408	CRAWFORD	RANDOLPH TWP	PENNCREST S D	1	0.5	0.5	0	0	35	0	12000	0	0	249		CRAWFORD TAX COLLECTION DISTRICT
200409	CRAWFORD	RICHMOND TWP	PENNCREST S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200410	CRAWFORD	ROCKDALE TWP	PENNCREST S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200411	CRAWFORD	SAEGERTOWN BORO	PENNCREST S D	1	0.5	0.5	0	0	52	0	12000	0	0	261		CRAWFORD TAX COLLECTION DISTRICT
200412	CRAWFORD	STEUBEN TWP	PENNCREST S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200413	CRAWFORD	TOWNVILLE BORO	PENNCREST S D	0	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200414	CRAWFORD	TROY TWP	PENNCREST S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200415	CRAWFORD	VENANGO BORO	PENNCREST S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200416	CRAWFORD	VENANGO TWP	PENNCREST S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200417	CRAWFORD	WOODCOCK BORO	PENNCREST S D	1	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200418	CRAWFORD	WOODCOCK TWP	PENNCREST S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		CRAWFORD TAX COLLECTION DISTRICT
200419	VENANGO	PLUM TWP	PENNCREST S D	0	0.5	0.5	0	0	0	0	0	0	0			CRAWFORD TAX COLLECTION DISTRICT
200501	CRAWFORD	CENTERVILLE BORO	TITUSVILLE AREA S D	0	0.5	0.5	0	0	0	10	0	0	0		0	CRAWFORD TAX COLLECTION DISTRICT
200502	CRAWFORD	HYDETOWN BORO	TITUSVILLE AREA S D	1	0.5	0.5	0	0	0	10	0	0	0		0	CRAWFORD TAX COLLECTION DISTRICT
200503	CRAWFORD	OIL CREEK TWP	TITUSVILLE AREA S D	1	0.5	0.5	0	0	0	10	0	0	0		0	CRAWFORD TAX COLLECTION DISTRICT
200504	CRAWFORD	ROME TWP	TITUSVILLE AREA S D	1	0.5	0.5	0	0	0	10	0	0	0		0	CRAWFORD TAX COLLECTION DISTRICT
200505	CRAWFORD	TITUSVILLE CITY	TITUSVILLE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	CRAWFORD TAX COLLECTION DISTRICT
200506	VENANGO	ALLEGHENY TWP	TITUSVILLE AREA S D	0	0.5	0.5	0	0	0	10	0	0	0		0	CRAWFORD TAX COLLECTION DISTRICT
200507	VENANGO	CHERRYTREE TWP	TITUSVILLE AREA S D	1	0.5	0.5	0	0	0	10	0	0	0		0	CRAWFORD TAX COLLECTION DISTRICT
200508	VENANGO	OILCREEK TWP	TITUSVILLE AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	CRAWFORD TAX COLLECTION DISTRICT
200509	VENANGO	PLEASANTVILLE BORO	TITUSVILLE AREA S D	1	0.5	0.5	0	0	0	10	0	0	0		0	CRAWFORD TAX COLLECTION DISTRICT
200510	WARREN	SOUTHWEST TWP	TITUSVILLE AREA S D	0	0.5	0.5	0	0	0	10	0	0	0		0	CRAWFORD TAX COLLECTION DISTRICT
210101	CUMBERLAND	COOKE TWP	BIG SPRING S D	1	0.5	1.15	0	0	0	10	0	0	47		47	CUMBERLAND TAX COLLECTION DISTRICT
210102	CUMBERLAND	LOWER FRANKFORD TWP	BIG SPRING S D	1	0.5	1.15	0	0	0	10	0	0	47		47	CUMBERLAND TAX COLLECTION DISTRICT
210103	CUMBERLAND	LOWER MIFFLIN TWP	BIG SPRING S D	1	0.5	1.15	0	0	0	10	0	0	47		47	CUMBERLAND TAX COLLECTION DISTRICT
210104	CUMBERLAND	NEWVILLE BORO	BIG SPRING S D	2.5	2	1.15	0	0	47	5	12000	0	47	47	47	CUMBERLAND TAX COLLECTION DISTRICT
210105	CUMBERLAND	NORTH NEWTON TWP	BIG SPRING S D	0	0.5	1.15	0	0	0	10	0	0	47		47	CUMBERLAND TAX COLLECTION DISTRICT
210106	CUMBERLAND	PENN TWP	BIG SPRING S D	0.5	0.5	1.15	0	0	47	5	12000	0	47	47	47	CUMBERLAND TAX COLLECTION DISTRICT
210107	CUMBERLAND	SOUTH NEWTON TWP	BIG SPRING S D	1	0.5	1.15	0	0	47	5	12000	0	47	47	47	CUMBERLAND TAX COLLECTION DISTRICT
210108	CUMBERLAND	UPPER FRANKFORD TWP	BIG SPRING S D	0	0.5	1.15	0	0	0	10	0	0	47		47	CUMBERLAND TAX COLLECTION DISTRICT
210109	CUMBERLAND	UPPER MIFFLIN TWP	BIG SPRING S D	1	0.5	1.15	0	0	0	10	0	0	47		47	CUMBERLAND TAX COLLECTION DISTRICT
210110	CUMBERLAND	WEST PENNSBORO TWP	BIG SPRING S D	1	0.5	1.15	0	0	0	10	0	0	47		47	CUMBERLAND TAX COLLECTION DISTRICT
210201	CUMBERLAND	CAMP HILL BORO	CAMP HILL S D	1	0.5	1.5	0	0	42	10	12000	0	47	47	47	CUMBERLAND TAX COLLECTION DISTRICT
210301	CUMBERLAND	CARLISLE BORO	CARLISLE AREA S D	1	0.5	1.1	0	0	52	0	12000	0	47	47		CUMBERLAND TAX COLLECTION DISTRICT
210302	CUMBERLAND	DICKINSON TWP	CARLISLE AREA S D	1	0.5	1.1	0	0	52	0	12000	0	47	47		CUMBERLAND TAX COLLECTION DISTRICT
210303	CUMBERLAND	MT HOLLY SPRINGS BORO	CARLISLE AREA S D	1	0.5	1.1	0	0	52	0	12000	0	47	47		CUMBERLAND TAX COLLECTION DISTRICT
210304	CUMBERLAND	NORTH MIDDLETON TWP	CARLISLE AREA S D	1	0.5	1.1	0	0	52	0	12000	0	47	47		CUMBERLAND TAX COLLECTION DISTRICT
210401	CUMBERLAND	HAMPDEN TWP	CUMBERLAND VALLEY S D	1	0.5	1.1	0	0	47	5	12000	0	47	47	47	CUMBERLAND TAX COLLECTION DISTRICT
210402	CUMBERLAND	MIDDLESEX TWP	CUMBERLAND VALLEY S D	1	0.5	1.1	0	0	47	5	12000	0	47	47	47	CUMBERLAND TAX COLLECTION DISTRICT
210403	CUMBERLAND	MONROE TWP	CUMBERLAND VALLEY S D	0.5	0.5	1.1	0	0	47	5	12000	0	47	47	47	CUMBERLAND TAX COLLECTION DISTRICT
210404	CUMBERLAND	SILVER SPRING TWP	CUMBERLAND VALLEY S D	1	0.6	1.1	0	0	47	5	12000	0	47	47	47	CUMBERLAND TAX COLLECTION DISTRICT
210501	CUMBERLAND	EAST PENNSBORO TWP	EAST PENNSBORO AREA S D	1	0.5	1.1	0	0	47	5	12000	0	47	47	47	CUMBERLAND TAX COLLECTION DISTRICT
210601	CUMBERLAND	MECHANICSBURG BORO	MECHANICSBURG AREA S D	1	0.5	1.2	0	0	47	5	12000	0	47	47	47	CUMBERLAND TAX COLLECTION DISTRICT
210602	CUMBERLAND	SHIREMANSTOWN BORO	MECHANICSBURG AREA S D	1	0.5	1.2	0	0	47	5	12000	0	47	47	47	CUMBERLAND TAX COLLECTION DISTRICT
210603	CUMBERLAND	UPPER ALLEN TWP	MECHANICSBURG AREA S D	1	0.5	1.2	0	0	47	5	12000	0	47	47	47	CUMBERLAND TAX COLLECTION DISTRICT
210604	CUMBERLAND	LOWER ALLEN TWP	MECHANICSBURG AREA S D	1	0.6	1.2	0	0	47	5	12000	0	47	47	47	CUMBERLAND TAX COLLECTION DISTRICT
210701	CUMBERLAND	HOPEWELL TWP	SHIPPENSBURG AREA S D	0	0.5	0.9	0	0	5	5	0	0	47	47	47	CUMBERLAND TAX COLLECTION DISTRICT
210702	CUMBERLAND	NEWBURG BORO	SHIPPENSBURG AREA S D	0.5	0.5	0.9	0	0	0	10	0	0	47		47	CUMBERLAND TAX COLLECTION DISTRICT
210703	CUMBERLAND / FRANKLIN	SHIPPENSBURG BORO	SHIPPENSBURG AREA S D	1	0.5	0.9	0	0	47	5	12000	0	47	47	47	CUMBERLAND TAX COLLECTION DISTRICT
210704	CUMBERLAND	SHIPPENSBURG TWP	SHIPPENSBURG AREA S D	1	0.5	0.9	0	0	47	5	12000	0	47	47	47	CUMBERLAND TAX COLLECTION DISTRICT
210705	CUMBERLAND	SOUTHAMPTON TWP	SHIPPENSBURG AREA S D	0	0.5	0.9	0	0	5	5	0	0	47	47	47	CUMBERLAND TAX COLLECTION DISTRICT
210706	FRANKLIN	ORRSTOWN BORO	SHIPPENSBURG AREA S D	0.5	0.5	0.9	0	0	0	10	0	0	47		47	CUMBERLAND TAX COLLECTION DISTRICT
210707	FRANKLIN	SOUTHAMPTON TWP	SHIPPENSBURG AREA S D	1	0.5	0.9	0	0	0	10	0	0	47		47	CUMBERLAND TAX COLLECTION DISTRICT
210801	CUMBERLAND	SOUTH MIDDLETON TWP	SOUTH MIDDLETON S D	0.5	0.5	1.1	0	0	47	5	12000	0	47	47	47	CUMBERLAND TAX COLLECTION DISTRICT
210901	CUMBERLAND	LEMOYNE BORO	WEST SHORE S D	1	0.5	0.95	0	0	52	0	12000	0	47	47		CUMBERLAND TAX COLLECTION DISTRICT
210902	CUMBERLAND	LOWER ALLEN TWP	WEST SHORE S D	1	0.6	0.95	0	0	52	0	12000	0	47	47		CUMBERLAND TAX COLLECTION DISTRICT
210903	CUMBERLAND	NEW CUMBERLAND BORO	WEST SHORE S D	1	0.5	0.95	0	0	52	0	12000	0	47	47		CUMBERLAND TAX COLLECTION DISTRICT
210904	CUMBERLAND	WORMLEYSBURG BORO	WEST SHORE S D	1	0.5	0.95	0	0	52	0	12000	0	47	47		CUMBERLAND TAX COLLECTION DISTRICT
210905	YORK	FAIRVIEW TWP	WEST SHORE S D	1	0.5	0.95	0	0	52	0	12000	0	47	47		CUMBERLAND TAX COLLECTION DISTRICT
210906	YORK	GOLDSBORO BORO	WEST SHORE S D	1	0.5	0.95	0	0	0	0	0	0	47			CUMBERLAND TAX COLLECTION DISTRICT
210907	YORK	LEWISBERRY BORO	WEST SHORE S D	0.5	0.5	0.95	0	0	0	0	0	0	47			CUMBERLAND TAX COLLECTION DISTRICT
210908	YORK	NEWBERRY TWP	WEST SHORE S D	1	0.5	0.95	0	0	52	0	12000	0	47	47		CUMBERLAND TAX COLLECTION DISTRICT
220101	DAUPHIN	DAUPHIN BORO	CENTRAL DAUPHIN S D	1	0.5	1.5	0	0	0	0	0	0	2			DAUPHIN TAX COLLECTION DISTRICT
220102	DAUPHIN	LOWER PAXTON TWP	CENTRAL DAUPHIN S D	1	0.5	1.5	0	0	52	0	12000	0	2	2		DAUPHIN TAX COLLECTION DISTRICT
220103	DAUPHIN	MIDDLE PAXTON TWP	CENTRAL DAUPHIN S D	1	0.5	1.5	0	0	0	0	0	0	2			DAUPHIN TAX COLLECTION DISTRICT
220104	DAUPHIN	PAXTANG BORO	CENTRAL DAUPHIN S D	1	0.5	1.5	0	0	52	0	12000	0	2	2		DAUPHIN TAX COLLECTION DISTRICT
220105	DAUPHIN	PENBROOK BORO	CENTRAL DAUPHIN S D	1	0.5	1.5	0	0	52	0	12000	0	2	2		DAUPHIN TAX COLLECTION DISTRICT
220106	DAUPHIN	SWATARA TWP	CENTRAL DAUPHIN S D	1	0.5	1.5	0	0	52	0	12000	0	2	2		DAUPHIN TAX COLLECTION DISTRICT
220107	DAUPHIN	WEST HANOVER TWP	CENTRAL DAUPHIN S D	1	0.5	1.5	0	0	52	0	12000	0	2	2		DAUPHIN TAX COLLECTION DISTRICT
220201	DAUPHIN	DERRY TWP	DERRY TWP S D	1	0.5	0.5	0	0	47	5	12000	1000	2	2	2	DAUPHIN TAX COLLECTION DISTRICT
220301	DAUPHIN	HALIFAX BORO	HALIFAX AREA S D	0	0.5	0.5	0	0	0	0	0	0	2			DAUPHIN TAX COLLECTION DISTRICT
220302	DAUPHIN	HALIFAX TWP	HALIFAX AREA S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		DAUPHIN TAX COLLECTION DISTRICT
220303	DAUPHIN	JACKSON TWP	HALIFAX AREA S D	0	0.5	0.5	0	0	0	0	0	0	2			DAUPHIN TAX COLLECTION DISTRICT
220304	DAUPHIN	WAYNE TWP	HALIFAX AREA S D	0	0.5	0.5	0	0	0	0	0	0	2			DAUPHIN TAX COLLECTION DISTRICT
220401	DAUPHIN	HARRISBURG CITY	HARRISBURG CITY S D	1	1.5	0.5	0	0	151	5	24500	0	2	2	2	DAUPHIN TAX COLLECTION DISTRICT
220501	DAUPHIN	CONEWAGO TWP	LOWER DAUPHIN S D	1	0.5	0.5	0	0	0	10	0	0	2		2	DAUPHIN TAX COLLECTION DISTRICT
220502	DAUPHIN	EAST HANOVER TWP	LOWER DAUPHIN S D	1	0.5	0.5	0	0	5	5	12000	0	2	2	2	DAUPHIN TAX COLLECTION DISTRICT
220503	DAUPHIN	HUMMELSTOWN BORO	LOWER DAUPHIN S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	DAUPHIN TAX COLLECTION DISTRICT
220504	DAUPHIN	LONDONDERRY TWP	LOWER DAUPHIN S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	DAUPHIN TAX COLLECTION DISTRICT
220505	DAUPHIN	SOUTH HANOVER TWP	LOWER DAUPHIN S D	1	0.5	0.5	0	0	5	5	0	0	2	2	2	DAUPHIN TAX COLLECTION DISTRICT
220601	DAUPHIN	LOWER SWATARA TWP	MIDDLETOWN AREA S D	1	0.5	1.25	0	0	47	5	12000	12000	2	2	2	DAUPHIN TAX COLLECTION DISTRICT
220602	DAUPHIN	MIDDLETOWN BORO	MIDDLETOWN AREA S D	0.5	0.5	1.25	0	0	42	10	12000	12000	2	2	2	DAUPHIN TAX COLLECTION DISTRICT
220603	DAUPHIN	ROYALTON BORO	MIDDLETOWN AREA S D	1	0.5	1.25	0	0	0	10	0	12000	2		2	DAUPHIN TAX COLLECTION DISTRICT
220701	DAUPHIN	MILLERSBURG BORO	MILLERSBURG AREA S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		DAUPHIN TAX COLLECTION DISTRICT
220702	DAUPHIN	UPPER PAXTON TWP	MILLERSBURG AREA S D	1	0.5	0.5	0	0	0	0	0	0	2			DAUPHIN TAX COLLECTION DISTRICT
220801	DAUPHIN	HIGHSPIRE BORO	STEELTON-HIGHSPIRE S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		DAUPHIN TAX COLLECTION DISTRICT
220802	DAUPHIN	STEELTON BORO	STEELTON-HIGHSPIRE S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		DAUPHIN TAX COLLECTION DISTRICT
220901	DAUPHIN	SUSQUEHANNA TWP	SUSQUEHANNA TWP S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	DAUPHIN TAX COLLECTION DISTRICT
221001	DAUPHIN	BERRYSBURG BORO	UPPER DAUPHIN AREA S D	0.5	0.5	0.5	0	0	0	0	0	0	2			DAUPHIN TAX COLLECTION DISTRICT
221002	DAUPHIN	ELIZABETHVILLE BORO	UPPER DAUPHIN AREA S D	0.5	0.5	0.5	0	0	52	0	12000	0	2	2		DAUPHIN TAX COLLECTION DISTRICT
221003	DAUPHIN	GRATZ BORO	UPPER DAUPHIN AREA S D	1	0.5	0.5	0	0	52	0	12000	0	2	131		DAUPHIN TAX COLLECTION DISTRICT
221004	DAUPHIN	JEFFERSON TWP	UPPER DAUPHIN AREA S D	0	0.5	0.5	0	0	0	0	0	0	2			DAUPHIN TAX COLLECTION DISTRICT
221005	DAUPHIN	LYKENS BORO	UPPER DAUPHIN AREA S D	0	0.5	0.5	0	0	10	0	0	0	2	180		DAUPHIN TAX COLLECTION DISTRICT
221006	DAUPHIN	LYKENS TWP	UPPER DAUPHIN AREA S D	0	0.5	0.5	0	0	0	0	0	0	2			DAUPHIN TAX COLLECTION DISTRICT
221007	DAUPHIN	MIFFLIN TWP	UPPER DAUPHIN AREA S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		DAUPHIN TAX COLLECTION DISTRICT
221008	DAUPHIN	PILLOW BORO	UPPER DAUPHIN AREA S D	0	0.5	0.5	0	0	0	0	0	0	2			DAUPHIN TAX COLLECTION DISTRICT
221009	DAUPHIN	WASHINGTON TWP	UPPER DAUPHIN AREA S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		DAUPHIN TAX COLLECTION DISTRICT
221101	DAUPHIN	RUSH TWP	WILLIAMS VALLEY S D	0	0.5	0.5	0	0	0	10	0	0	2		0	DAUPHIN TAX COLLECTION DISTRICT
221102	DAUPHIN	WICONISCO TWP	WILLIAMS VALLEY S D	1	0.5	0.5	0	0	5	5	0	0	2	0	0	DAUPHIN TAX COLLECTION DISTRICT
221103	DAUPHIN	WILLIAMS TWP	WILLIAMS VALLEY S D	0	0.5	0.5	0	0	5	5	0	0	2	2	0	DAUPHIN TAX COLLECTION DISTRICT
221104	DAUPHIN	WILLIAMSTOWN BORO	WILLIAMS VALLEY S D	1	0.5	0.5	0	0	5	5	0	0	2	2	0	DAUPHIN TAX COLLECTION DISTRICT
221105	SCHUYLKILL	PORTER TWP	WILLIAMS VALLEY S D	0.5	0.5	0.5	0	0	47	5	12000	0	2	0	0	DAUPHIN TAX COLLECTION DISTRICT
221106	SCHUYLKILL	TOWER CITY BORO	WILLIAMS VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	2	0	0	DAUPHIN TAX COLLECTION DISTRICT
230101	DELAWARE	CHESTER CITY	CHESTER-UPLAND S D	2	3.75	0	0	0	52	0	12000	0	2	55		DELAWARE TAX COLLECTION DISTRICT
230102	DELAWARE	CHESTER TWP	CHESTER-UPLAND S D	1	1	0	0	0	52	0	12000	0	2	2		DELAWARE TAX COLLECTION DISTRICT
230103	DELAWARE	UPLAND BORO	CHESTER-UPLAND S D	1	1	0	0	0	52	0	12000	0	2	302		DELAWARE TAX COLLECTION DISTRICT
230201	DELAWARE	LOWER CHICHESTER TWP	CHICHESTER S D	1	1	0	0	0	52	0	12000	0	2	2		DELAWARE TAX COLLECTION DISTRICT
230202	DELAWARE	MARCUS HOOK BORO	CHICHESTER S D	1	1	0	0	0	52	0	12000	0	2	2		DELAWARE TAX COLLECTION DISTRICT
230203	DELAWARE	TRAINER BORO	CHICHESTER S D	1	1	0	0	0	52	0	12000	0	2	2		DELAWARE TAX COLLECTION DISTRICT
230204	DELAWARE	UPPER CHICHESTER TWP	CHICHESTER S D	1	1	0	0	0	52	0	12000	0	2	2		DELAWARE TAX COLLECTION DISTRICT
230301	DELAWARE	BETHEL TWP	GARNET VALLEY S D	0	0	0	0	0	0	0	0	0	2			DELAWARE TAX COLLECTION DISTRICT
230302	DELAWARE	CHESTER HEIGHTS BORO	GARNET VALLEY S D	0	0	0	0	0	52	0	12000	0	2	0		DELAWARE TAX COLLECTION DISTRICT
230303	DELAWARE	CONCORD TWP	GARNET VALLEY S D	0	0	0	0	0	52	0	12000	0	2	0		DELAWARE TAX COLLECTION DISTRICT
230401	DELAWARE	HAVERFORD TWP	HAVERFORD TWP S D	0	0	0	0	0	52	0	12000	0	2	137		DELAWARE TAX COLLECTION DISTRICT
230501	DELAWARE	GLENOLDEN BORO	INTERBORO S D	0	0	0	0	0	52	0	12000	0	2	128		DELAWARE TAX COLLECTION DISTRICT
230502	DELAWARE	NORWOOD BORO	INTERBORO S D	0	0	0	0	0	52	0	12000	0	2	2		DELAWARE TAX COLLECTION DISTRICT
230503	DELAWARE	PROSPECT PARK BORO	INTERBORO S D	1	1	0	0	0	52	0	12000	0	2	2		DELAWARE TAX COLLECTION DISTRICT
230504	DELAWARE	TINICUM TWP	INTERBORO S D	1	1	0	0	0	52	0	12000	0	2	2		DELAWARE TAX COLLECTION DISTRICT
230601	DELAWARE	MARPLE TWP	MARPLE NEWTOWN S D	0	0	0	0	0	52	0	12000	0	2	187		DELAWARE TAX COLLECTION DISTRICT
230602	DELAWARE	NEWTOWN TWP	MARPLE NEWTOWN S D	0	0	0	0	0	52	0	12000	0	2	2		DELAWARE TAX COLLECTION DISTRICT
230701	DELAWARE	ASTON TWP	PENN-DELCO S D	1	0.5	0.5	0	0	0	0	0	0	2			DELAWARE TAX COLLECTION DISTRICT
230702	DELAWARE	BROOKHAVEN BORO	PENN-DELCO S D	1	0.5	0.5	0	0	0	0	0	0	2			DELAWARE TAX COLLECTION DISTRICT
230703	DELAWARE	PARKSIDE BORO	PENN-DELCO S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		DELAWARE TAX COLLECTION DISTRICT
230801	DELAWARE	RADNOR TWP	RADNOR TOWNSHIP S D	0	0	0	0	0	52	0	12000	0	2	2		DELAWARE TAX COLLECTION DISTRICT
230901	DELAWARE	EDDYSTONE BORO	RIDLEY S D	1	1	0	0	0	52	0	12000	0	2	2		DELAWARE TAX COLLECTION DISTRICT
230902	DELAWARE	RIDLEY PARK BORO	RIDLEY S D	1	1	0	12000	0	52	0	12000	0	2	2		DELAWARE TAX COLLECTION DISTRICT
230903	DELAWARE	RIDLEY TWP	RIDLEY S D	0	0	0	0	0	52	0	12000	0	2	251		DELAWARE TAX COLLECTION DISTRICT
231001	DELAWARE	EDGMONT TWP	ROSE TREE MEDIA S D	0	0	0	0	0	47	5	12000	0	2	0	0	DELAWARE TAX COLLECTION DISTRICT
231002	DELAWARE	MEDIA BORO	ROSE TREE MEDIA S D	1	1	0	0	0	42	10	12000	0	2	2	2	DELAWARE TAX COLLECTION DISTRICT
231003	DELAWARE	MIDDLETOWN TWP	ROSE TREE MEDIA S D	0	0	0	0	0	42	10	12000	0	2	0	0	DELAWARE TAX COLLECTION DISTRICT
231004	DELAWARE	UPPER PROVIDENCE TWP	ROSE TREE MEDIA S D	1	1	0	12000	0	47	5	12000	0	2	2	0	DELAWARE TAX COLLECTION DISTRICT
231101	DELAWARE	COLLINGDALE BORO	SOUTHEAST DELCO S D	1	1	0	0	0	0	0	0	0	2			DELAWARE TAX COLLECTION DISTRICT
231102	DELAWARE	DARBY TWP	SOUTHEAST DELCO S D	1	1	0	0	0	52	0	12000	0	2	77		DELAWARE TAX COLLECTION DISTRICT
231103	DELAWARE	FOLCROFT BORO	SOUTHEAST DELCO S D	1	1	0	0	0	52	0	12000	0	2	2		DELAWARE TAX COLLECTION DISTRICT
231104	DELAWARE	SHARON HILL BORO	SOUTHEAST DELCO S D	1	1	0	0	0	52	0	12000	0	2	2		DELAWARE TAX COLLECTION DISTRICT
231201	DELAWARE	MORTON BORO	SPRINGFIELD S D	1	1	0	12000	0	52	0	12000	0	2	0		DELAWARE TAX COLLECTION DISTRICT
231202	DELAWARE	SPRINGFIELD TWP	SPRINGFIELD S D	1	1	0	0	0	52	0	12000	0	2	285		DELAWARE TAX COLLECTION DISTRICT
231301	DELAWARE	CLIFTON HEIGHTS BORO	UPPER DARBY S D	0	0	0	0	0	52	0	12000	0	2	0		DELAWARE TAX COLLECTION DISTRICT
231302	DELAWARE	MILLBOURNE BORO	UPPER DARBY S D	0	0	0	0	0	52	0	12000	0	2	0		DELAWARE TAX COLLECTION DISTRICT
231303	DELAWARE	UPPER DARBY TWP	UPPER DARBY S D	1	1	0	12000	0	52	0	12000	0	2	305		DELAWARE TAX COLLECTION DISTRICT
231401	DELAWARE	NETHER PROVIDENCE TWP	WALLINGFRD-SWARTHMR S D	0	0	0	0	0	52	0	12000	0	2	0		DELAWARE TAX COLLECTION DISTRICT
231402	DELAWARE	ROSE VALLEY BORO	WALLINGFRD-SWARTHMR S D	0	0	0	0	0	0	0	0	0	2			DELAWARE TAX COLLECTION DISTRICT
231403	DELAWARE	RUTLEDGE BORO	WALLINGFRD-SWARTHMR S D	0	0	0	0	0	0	0	0	0	2			DELAWARE TAX COLLECTION DISTRICT
231404	DELAWARE	SWARTHMORE BORO	WALLINGFRD-SWARTHMR S D	1	1	0	12000	0	52	0	12000	0	2	0		DELAWARE TAX COLLECTION DISTRICT
231501	DELAWARE	ALDAN BORO	WILLIAM PENN S D	1	1	0	0	0	52	0	12000	0	2	5		DELAWARE TAX COLLECTION DISTRICT
231502	DELAWARE	COLWYN BORO	WILLIAM PENN S D	1	1	0	0	0	52	0	12000	0	2	2		DELAWARE TAX COLLECTION DISTRICT
231503	DELAWARE	DARBY BORO	WILLIAM PENN S D	1	1	0	0	0	52	0	12000	0	2	2		DELAWARE TAX COLLECTION DISTRICT
231504	DELAWARE	EAST LANSDOWNE BORO	WILLIAM PENN S D	1	1	0	12000	0	0	0	0	0	2			DELAWARE TAX COLLECTION DISTRICT
231505	DELAWARE	LANSDOWNE BORO	WILLIAM PENN S D	1	1	0	0	0	52	0	12000	0	2	2		DELAWARE TAX COLLECTION DISTRICT
231506	DELAWARE	YEADON BORO	WILLIAM PENN S D	1	1	0	0	0	52	0	12000	0	2	2		DELAWARE TAX COLLECTION DISTRICT
240101	ELK	JOHNSONBURG BORO	JOHNSONBURG AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	ELK TAX COLLECTION DISTRICT
240102	ELK	JONES TWP	JOHNSONBURG AREA S D	1	0.5	0.5	0	0	0	5	0	0	0		0	ELK TAX COLLECTION DISTRICT
240103	ELK	RIDGWAY TWP	JOHNSONBURG AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	ELK TAX COLLECTION DISTRICT
240201	ELK	HORTON TWP	RIDGWAY AREA S D	1	0.5	0.73	0	0	47	5	12000	0	0	0	0	ELK TAX COLLECTION DISTRICT
240202	ELK	RIDGWAY BORO	RIDGWAY AREA S D	1	0.67	0.73	0	0	47	5	12000	0	0	0	0	ELK TAX COLLECTION DISTRICT
240203	ELK	RIDGWAY TWP	RIDGWAY AREA S D	1	0.5	0.73	0	0	47	5	12000	0	0	0	0	ELK TAX COLLECTION DISTRICT
240204	ELK	SPRING CREEK TWP	RIDGWAY AREA S D	1	0.5	0.73	0	0	0	10	0	0	0		0	ELK TAX COLLECTION DISTRICT
240301	ELK	BENEZETTE TWP	ST MARYS AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	ELK TAX COLLECTION DISTRICT
240302	ELK	FOX TWP	ST MARYS AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	ELK TAX COLLECTION DISTRICT
240303	ELK	JAY TWP	ST MARYS AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	ELK TAX COLLECTION DISTRICT
240304	ELK	ST MARYS CITY	ST MARYS AREA S D	1	1	0.5	0	0	47	5	12000	0	0	0	0	ELK TAX COLLECTION DISTRICT
250101	CRAWFORD	SPARTA TWP	CORRY AREA S D	0.5	0.5	0.5	0	0	0	0	0	0	0			ERIE TAX COLLECTION DISTRICT
250102	CRAWFORD	SPARTANSBURG BORO	CORRY AREA S D	0	0.5	0.5	0	0	52	0	12000	0	0	282		ERIE TAX COLLECTION DISTRICT
250103	ERIE	CONCORD TWP	CORRY AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			ERIE TAX COLLECTION DISTRICT
250104	ERIE	CORRY CITY	CORRY AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		ERIE TAX COLLECTION DISTRICT
250105	ERIE	ELGIN BORO	CORRY AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			ERIE TAX COLLECTION DISTRICT
250106	ERIE	WAYNE TWP	CORRY AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			ERIE TAX COLLECTION DISTRICT
250107	WARREN	COLUMBUS TWP	CORRY AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			ERIE TAX COLLECTION DISTRICT
250108	WARREN	SPRING CREEK TWP	CORRY AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			ERIE TAX COLLECTION DISTRICT
250201	ERIE	ERIE CITY	ERIE CITY S D	1.65	1.15	0.5	0	0	47	5	12000	0	0	0	12	ERIE TAX COLLECTION DISTRICT
250301	ERIE	FAIRVIEW TWP	FAIRVIEW S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	104	ERIE TAX COLLECTION DISTRICT
250401	ERIE	LE BOEUF TWP	FORT LEBOEUF S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	ERIE TAX COLLECTION DISTRICT
250402	ERIE	MILL VILLAGE BORO	FORT LEBOEUF S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	ERIE TAX COLLECTION DISTRICT
250403	ERIE	SUMMIT TWP	FORT LEBOEUF S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	ERIE TAX COLLECTION DISTRICT
250404	ERIE	WATERFORD BORO	FORT LEBOEUF S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	ERIE TAX COLLECTION DISTRICT
250405	ERIE	WATERFORD TWP	FORT LEBOEUF S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	ERIE TAX COLLECTION DISTRICT
250501	ERIE	EDINBORO BORO	GENERAL MCLANE S D	1	1	0.5	0	0	47	5	12000	0	0	0	0	ERIE TAX COLLECTION DISTRICT
250502	ERIE	FRANKLIN TWP	GENERAL MCLANE S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	ERIE TAX COLLECTION DISTRICT
250503	ERIE	MCKEAN TWP	GENERAL MCLANE S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	ERIE TAX COLLECTION DISTRICT
250504	ERIE	MCKEAN BORO	GENERAL MCLANE S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	ERIE TAX COLLECTION DISTRICT
250505	ERIE	WASHINGTON TWP	GENERAL MCLANE S D	1	0.5	0.5	0	0	47	5	12000	0	0	12	0	ERIE TAX COLLECTION DISTRICT
250601	ERIE	GIRARD BORO	GIRARD S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	ERIE TAX COLLECTION DISTRICT
250602	ERIE	GIRARD TWP	GIRARD S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	ERIE TAX COLLECTION DISTRICT
250603	ERIE	LAKE CITY BORO	GIRARD S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	ERIE TAX COLLECTION DISTRICT
250701	ERIE	HARBORCREEK TWP	HARBOR CREEK S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	ERIE TAX COLLECTION DISTRICT
250801	ERIE	LAWRENCE PARK TWP	IROQUOIS S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	ERIE TAX COLLECTION DISTRICT
250802	ERIE	WESLEYVILLE BORO	IROQUOIS S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	ERIE TAX COLLECTION DISTRICT
250901	ERIE	MILLCREEK TWP	MILLCREEK TOWNSHIP S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	ERIE TAX COLLECTION DISTRICT
251001	ERIE	NORTH EAST BORO	NORTH EAST S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		ERIE TAX COLLECTION DISTRICT
251002	ERIE	NORTH EAST TWP	NORTH EAST S D	1	0.5	0.5	0	0	52	0	12000	0	0	12		ERIE TAX COLLECTION DISTRICT
251101	ERIE	ALBION BORO	NORTHWESTERN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		ERIE TAX COLLECTION DISTRICT
251102	ERIE	CONNEAUT TWP	NORTHWESTERN S D	1	0.5	0.5	0	0	52	0	12000	0	0	62		ERIE TAX COLLECTION DISTRICT
251103	ERIE	CRANESVILLE BORO	NORTHWESTERN S D	1	0.5	0.5	0	0	52	0	12000	0	0	71		ERIE TAX COLLECTION DISTRICT
251104	ERIE	ELK CREEK TWP	NORTHWESTERN S D	1	0.4	0.6	0	0	52	0	12000	0	0	0		ERIE TAX COLLECTION DISTRICT
251105	ERIE	PLATEA BORO	NORTHWESTERN S D	1	0.5	0.5	0	0	10	0	0	0	0	243		ERIE TAX COLLECTION DISTRICT
251106	ERIE	SPRINGFIELD TWP	NORTHWESTERN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		ERIE TAX COLLECTION DISTRICT
251201	CRAWFORD	BLOOMFIELD TWP	UNION CITY AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			ERIE TAX COLLECTION DISTRICT
251202	ERIE	UNION CITY BORO	UNION CITY AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		ERIE TAX COLLECTION DISTRICT
251203	ERIE	UNION TWP	UNION CITY AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			ERIE TAX COLLECTION DISTRICT
251301	ERIE	AMITY TWP	WATTSBURG AREA S D	1	0.5	0.5	0	0	0	10	0	5000	0		12	ERIE TAX COLLECTION DISTRICT
251302	ERIE	GREENE TWP	WATTSBURG AREA S D	1	0.5	0.5	0	0	47	5	12000	5000	0	0	12	ERIE TAX COLLECTION DISTRICT
251303	ERIE	GREENFIELD TWP	WATTSBURG AREA S D	1	0.5	0.5	0	0	5	5	0	5000	0	0	12	ERIE TAX COLLECTION DISTRICT
251304	ERIE	VENANGO TWP	WATTSBURG AREA S D	1	0.5	0.5	0	0	0	10	0	5000	0		12	ERIE TAX COLLECTION DISTRICT
251305	ERIE	WATTSBURG BORO	WATTSBURG AREA S D	0.5	0.5	0.5	0	0	47	5	12000	5000	0	0	12	ERIE TAX COLLECTION DISTRICT
260101	FAYETTE	FAIRCHANCE BORO	ALBERT GALLATIN A S D	1	0.5	0.5	0	0	5	5	0	0	37	0	0	FAYETTE TAX COLLECTION DISTRICT
260102	FAYETTE	GEORGES TWP	ALBERT GALLATIN A S D	1	0.5	0.5	0	0	47	5	12000	0	37	37	37	FAYETTE TAX COLLECTION DISTRICT
260103	FAYETTE	GERMAN TWP	ALBERT GALLATIN A S D	1	0.5	0.5	0	0	47	5	12000	0	37	37	37	FAYETTE TAX COLLECTION DISTRICT
260104	FAYETTE	MASONTOWN BORO	ALBERT GALLATIN A S D	1	0.5	0.5	0	0	47	5	12000	0	37	0	0	FAYETTE TAX COLLECTION DISTRICT
260105	FAYETTE	NICHOLSON TWP	ALBERT GALLATIN A S D	1	0.5	0.5	0	0	5	5	0	0	37	37	0	FAYETTE TAX COLLECTION DISTRICT
260106	FAYETTE	POINT MARION BORO	ALBERT GALLATIN A S D	0	0.5	0.5	0	0	5	5	0	0	37	37	0	FAYETTE TAX COLLECTION DISTRICT
260107	FAYETTE	SMITHFIELD BORO	ALBERT GALLATIN A S D	1	0.5	0.5	0	0	47	5	12000	0	37	37	37	FAYETTE TAX COLLECTION DISTRICT
260108	FAYETTE	SPRINGHILL TWP	ALBERT GALLATIN A S D	1	0.5	0.5	0	0	5	5	0	0	37	37	0	FAYETTE TAX COLLECTION DISTRICT
260201	FAYETTE	BROWNSVILLE BORO	BROWNSVILLE AREA S D	1	0.5	0.5	0	0	5	5	0	0	37	37	37	FAYETTE TAX COLLECTION DISTRICT
260202	FAYETTE	BROWNSVILLE TWP	BROWNSVILLE AREA S D	1	0.5	0.5	0	0	5	5	0	0	37	37	37	FAYETTE TAX COLLECTION DISTRICT
260203	FAYETTE	LUZERNE TWP	BROWNSVILLE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	37	37	37	FAYETTE TAX COLLECTION DISTRICT
260204	FAYETTE	REDSTONE TWP	BROWNSVILLE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	37	37	37	FAYETTE TAX COLLECTION DISTRICT
260205	WASHINGTON	WEST BROWNSVILLE BORO	BROWNSVILLE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	37	2	2	FAYETTE TAX COLLECTION DISTRICT
260301	FAYETTE	BULLSKIN TWP	CONNELLSVILLE AREA S D	1	0.5	0.5	0	0	0	0	0	0	37			FAYETTE TAX COLLECTION DISTRICT
260302	FAYETTE	CONNELLSVILLE CITY	CONNELLSVILLE AREA S D	1	0.5	0.5	0	0	52	0	12000	0	37	37		FAYETTE TAX COLLECTION DISTRICT
260303	FAYETTE	CONNELLSVILLE TWP	CONNELLSVILLE AREA S D	1	0.5	0.5	0	0	52	0	12000	0	37	37		FAYETTE TAX COLLECTION DISTRICT
260304	FAYETTE	DAWSON BORO	CONNELLSVILLE AREA S D	1	0.5	0.5	0	0	0	0	0	0	37			FAYETTE TAX COLLECTION DISTRICT
260305	FAYETTE	DUNBAR BORO	CONNELLSVILLE AREA S D	0	0.5	0.5	0	0	0	0	0	0	37			FAYETTE TAX COLLECTION DISTRICT
260306	FAYETTE	DUNBAR TWP	CONNELLSVILLE AREA S D	1	0.5	0.5	0	0	0	0	0	0	37			FAYETTE TAX COLLECTION DISTRICT
260307	FAYETTE	SALTLICK TWP	CONNELLSVILLE AREA S D	0	0.5	0.5	0	0	0	0	0	0	37			FAYETTE TAX COLLECTION DISTRICT
260308	FAYETTE	SOUTH CONNELLSVILLE BORO	CONNELLSVILLE AREA S D	1	0.5	0.5	0	0	10	0	0	0	37	276		FAYETTE TAX COLLECTION DISTRICT
260309	FAYETTE	SPRINGFIELD TWP	CONNELLSVILLE AREA S D	1	0.5	0.5	0	0	0	0	0	0	37			FAYETTE TAX COLLECTION DISTRICT
260310	FAYETTE	VANDERBILT BORO	CONNELLSVILLE AREA S D	1	0.5	0.5	0	0	0	0	0	0	37			FAYETTE TAX COLLECTION DISTRICT
260401	FAYETTE	JEFFERSON TWP	FRAZIER S D	1	0.5	0.5	0	0	5	5	0	0	37	146	147	FAYETTE TAX COLLECTION DISTRICT
260402	FAYETTE	LOWER TYRONE TWP	FRAZIER S D	1	0.5	0.5	0	0	5	5	0	0	37	37	173	FAYETTE TAX COLLECTION DISTRICT
260403	FAYETTE	NEWELL BORO	FRAZIER S D	1	0.5	0.5	0	0	5	5	500	0	37	214	215	FAYETTE TAX COLLECTION DISTRICT
260404	FAYETTE	PERRY TWP	FRAZIER S D	1	0.5	0.5	0	0	47	5	12000	0	37	37	233	FAYETTE TAX COLLECTION DISTRICT
260405	FAYETTE	PERRYOPOLIS BORO	FRAZIER S D	1	0.5	0.5	0	0	5	5	0	0	37	234	235	FAYETTE TAX COLLECTION DISTRICT
260501	FAYETTE	MENALLEN TWP	LAUREL HIGHLANDS S D	1	0.5	0.5	0	0	47	5	12000	0	37	37	37	FAYETTE TAX COLLECTION DISTRICT
260502	FAYETTE	NORTH UNION TWP	LAUREL HIGHLANDS S D	1	0.5	0.5	0	0	47	5	12000	0	37	37	37	FAYETTE TAX COLLECTION DISTRICT
260503	FAYETTE	SOUTH UNION TWP	LAUREL HIGHLANDS S D	1	0.5	0.5	0	0	47	5	12000	0	37	37	37	FAYETTE TAX COLLECTION DISTRICT
260601	FAYETTE	FRANKLIN TWP	UNIONTOWN AREA S D	1	0.5	0.5	0	0	5	5	0	0	37	37	37	FAYETTE TAX COLLECTION DISTRICT
260602	FAYETTE	GERMAN TWP	UNIONTOWN AREA S D	1	0.5	0.5	0	0	47	5	12000	0	37	37	37	FAYETTE TAX COLLECTION DISTRICT
260603	FAYETTE	HENRY CLAY TWP	UNIONTOWN AREA S D	1	0.5	0.5	0	0	5	5	0	0	37	37	37	FAYETTE TAX COLLECTION DISTRICT
260604	FAYETTE	MARKLEYSBURG BORO	UNIONTOWN AREA S D	0	0.5	0.5	0	0	0	10	0	0	37		37	FAYETTE TAX COLLECTION DISTRICT
260605	FAYETTE	MENALLEN TWP	UNIONTOWN AREA S D	1	0.5	0.5	0	0	47	5	12000	0	37	37	37	FAYETTE TAX COLLECTION DISTRICT
260606	FAYETTE	OHIOPYLE BORO	UNIONTOWN AREA S D	1	0.5	0.5	0	0	25	5	12000	0	37	37	37	FAYETTE TAX COLLECTION DISTRICT
260607	FAYETTE	STEWART TWP	UNIONTOWN AREA S D	1	0.5	0.5	0	0	5	5	0	0	37	37	37	FAYETTE TAX COLLECTION DISTRICT
260608	FAYETTE	UNIONTOWN CITY	UNIONTOWN AREA S D	1	0.5	0.5	0	0	47	5	12000	0	37	37	37	FAYETTE TAX COLLECTION DISTRICT
260609	FAYETTE	WHARTON TWP	UNIONTOWN AREA S D	1	0.5	0.5	0	0	47	5	12000	0	37	37	37	FAYETTE TAX COLLECTION DISTRICT
270101	ELK	MILLSTONE TWP	FOREST AREA S D	1	0.5	0.5	0	0	0	10	0	0	2		2	FOREST TAX COLLECTION DISTRICT
270102	FOREST	BARNETT TWP	FOREST AREA S D	1	0.5	0.5	0	0	5	5	0	0	2	2	2	FOREST TAX COLLECTION DISTRICT
270103	FOREST	GREEN TWP	FOREST AREA S D	1	0.5	0.5	0	0	0	10	0	0	2		2	FOREST TAX COLLECTION DISTRICT
270104	FOREST	HARMONY TWP	FOREST AREA S D	0	0.5	0.5	0	0	5	5	0	0	2	2	2	FOREST TAX COLLECTION DISTRICT
270105	FOREST	HICKORY TWP	FOREST AREA S D	1	0.5	0.5	0	0	42	10	12000	0	2	2	2	FOREST TAX COLLECTION DISTRICT
270106	FOREST	HOWE TWP	FOREST AREA S D	0	0	1	0	0	47	5	12000	0	2	2	2	FOREST TAX COLLECTION DISTRICT
270107	FOREST	JENKS TWP	FOREST AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	2	2	2	FOREST TAX COLLECTION DISTRICT
270108	FOREST	KINGSLEY TWP	FOREST AREA S D	0	0.5	0.5	0	0	0	10	0	0	2		2	FOREST TAX COLLECTION DISTRICT
270109	FOREST	TIONESTA BORO	FOREST AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	FOREST TAX COLLECTION DISTRICT
270110	FOREST	TIONESTA TWP	FOREST AREA S D	0	0.5	0.5	0	0	0	10	0	0	2		2	FOREST TAX COLLECTION DISTRICT
270111	VENANGO	PRESIDENT TWP	FOREST AREA S D	0	0.5	0.5	0	0	0	10	0	0	2		2	FOREST TAX COLLECTION DISTRICT
280101	FRANKLIN	CHAMBERSBURG BORO	CHAMBERSBURG AREA S D	1	0.5	1.2	0	0	47	5	12000	12000	13	13	13	FRANKLIN TAX COLLECTION DISTRICT
280102	FRANKLIN	GREENE TWP	CHAMBERSBURG AREA S D	1	0.5	1.2	0	0	0	10	0	12000	13		13	FRANKLIN TAX COLLECTION DISTRICT
280103	FRANKLIN	GUILFORD TWP	CHAMBERSBURG AREA S D	1	0.5	1.2	0	0	47	5	12000	12000	13	13	13	FRANKLIN TAX COLLECTION DISTRICT
280104	FRANKLIN	HAMILTON TWP	CHAMBERSBURG AREA S D	1	0.5	1.2	0	0	0	10	0	12000	13		13	FRANKLIN TAX COLLECTION DISTRICT
280105	FRANKLIN	LETTERKENNY TWP	CHAMBERSBURG AREA S D	1	0.5	1.2	0	0	0	10	0	12000	13		13	FRANKLIN TAX COLLECTION DISTRICT
280106	FRANKLIN	LURGAN TWP	CHAMBERSBURG AREA S D	1	0.5	1.2	0	0	0	10	0	12000	13		13	FRANKLIN TAX COLLECTION DISTRICT
280201	FRANKLIN	FANNETT TWP	FANNETT-METAL S D	1	0.5	0.5	0	0	0	0	0	0	13			FRANKLIN TAX COLLECTION DISTRICT
280202	FRANKLIN	METAL TOWNSHIP	FANNETT-METAL S D	0	0.5	0.5	0	0	52	0	12000	0	13	13		FRANKLIN TAX COLLECTION DISTRICT
280203	PERRY	TOBOYNE TWP	FANNETT-METAL S D	1	0.5	0.5	0	0	0	0	0	0	13			FRANKLIN TAX COLLECTION DISTRICT
280301	FRANKLIN	ANTRIM TWP	GREENCASTLE-ANTRIM S D	0	0.5	0.5	0	0	47	5	12000	12000	13	13	13	FRANKLIN TAX COLLECTION DISTRICT
280302	FRANKLIN	GREENCASTLE BORO	GREENCASTLE-ANTRIM S D	0.5	0.5	0.5	0	0	47	5	12000	0	13	13	13	FRANKLIN TAX COLLECTION DISTRICT
280401	FRANKLIN	MERCERSBURG BORO	TUSCARORA S D	0.5	0.5	0.5	0	0	52	0	12000	0	13	13		FRANKLIN TAX COLLECTION DISTRICT
280402	FRANKLIN	MONTGOMERY TWP	TUSCARORA S D	0	0.5	0.5	0	0	52	0	12000	0	13	13		FRANKLIN TAX COLLECTION DISTRICT
280403	FRANKLIN	PETERS TWP	TUSCARORA S D	0.5	0.5	0.5	0	0	52	0	12000	0	13	13		FRANKLIN TAX COLLECTION DISTRICT
280404	FRANKLIN	ST THOMAS TWP	TUSCARORA S D	0	0.5	0.5	0	0	0	0	0	0	13			FRANKLIN TAX COLLECTION DISTRICT
280405	FRANKLIN	WARREN TWP	TUSCARORA S D	0	0.5	0.5	0	0	0	0	0	0	13			FRANKLIN TAX COLLECTION DISTRICT
280501	FRANKLIN	GUILFORD TWP	WAYNESBORO AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	13	13	13	FRANKLIN TAX COLLECTION DISTRICT
280502	FRANKLIN	MONT ALTO BORO	WAYNESBORO AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	13	13	13	FRANKLIN TAX COLLECTION DISTRICT
280503	FRANKLIN	QUINCY TWP	WAYNESBORO AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	13	13	13	FRANKLIN TAX COLLECTION DISTRICT
280504	FRANKLIN	WASHINGTON TWP	WAYNESBORO AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	13	13	13	FRANKLIN TAX COLLECTION DISTRICT
280505	FRANKLIN	WAYNESBORO BORO	WAYNESBORO AREA S D	0.5	0.5	0.5	0	0	47	5	12000	12000	13	13	13	FRANKLIN TAX COLLECTION DISTRICT
290101	FULTON	AYR TWP	CENTRAL FULTON S D	0	0.5	0.5	0	0	0	0	0	0	2			FULTON TAX COLLECTION DISTRICT
290102	FULTON	LICKING CREEK TWP	CENTRAL FULTON S D	1	0.5	0.5	0	0	0	0	0	0	2			FULTON TAX COLLECTION DISTRICT
290103	FULTON	MCCONNELLSBURG BORO	CENTRAL FULTON S D	0	0.5	0.5	0	0	0	0	0	0	2			FULTON TAX COLLECTION DISTRICT
290104	FULTON	TODD TWP	CENTRAL FULTON S D	0	0.5	0.5	0	0	52	0	12000	0	2	6		FULTON TAX COLLECTION DISTRICT
290201	FULTON	DUBLIN TWP	FORBES ROAD S D	0	0.5	0.5	0	0	0	0	0	0	2			FULTON TAX COLLECTION DISTRICT
290202	FULTON	TAYLOR TWP	FORBES ROAD S D	0	0.5	0.5	0	0	0	0	0	0	2			FULTON TAX COLLECTION DISTRICT
290203	FULTON	WELLS TWP	FORBES ROAD S D	0	0.5	0.5	0	0	0	0	0	0	2			FULTON TAX COLLECTION DISTRICT
290301	FULTON	BELFAST TWP	SOUTHERN FULTON S D	0	0.5	0.5	0	0	0	0	0	0	2			FULTON TAX COLLECTION DISTRICT
290302	FULTON	BETHEL TWP	SOUTHERN FULTON S D	0	0.5	0.5	0	0	0	0	0	0	2			FULTON TAX COLLECTION DISTRICT
290303	FULTON	BRUSH CREEK TWP	SOUTHERN FULTON S D	0.5	0.5	0.5	0	0	0	0	0	0	2			FULTON TAX COLLECTION DISTRICT
290304	FULTON	THOMPSON TWP	SOUTHERN FULTON S D	0	0.5	0.5	0	0	0	0	0	0	2			FULTON TAX COLLECTION DISTRICT
290305	FULTON	UNION TWP	SOUTHERN FULTON S D	0	0.5	0.5	0	0	0	0	0	0	2			FULTON TAX COLLECTION DISTRICT
290306	FULTON	VALLEY-HI BORO	SOUTHERN FULTON S D	0.5	0.5	0.5	0	0	0	0	0	0	2			FULTON TAX COLLECTION DISTRICT
300101	GREENE	CARMICHAELS BORO	CARMICHAELS AREA S D	1	0.5	0.5	0	0	5	5	0	0	2	2	2	GREENE TAX COLLECTION DISTRICT
300102	GREENE	CUMBERLAND TWP	CARMICHAELS AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	GREENE TAX COLLECTION DISTRICT
300201	GREENE	FRANKLIN TWP	CENTRAL GREENE S D	1	0.5	0.5	0	0	10	0	0	0	2	2		GREENE TAX COLLECTION DISTRICT
300202	GREENE	PERRY TWP	CENTRAL GREENE S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		GREENE TAX COLLECTION DISTRICT
300203	GREENE	WASHINGTON TWP	CENTRAL GREENE S D	1	0.5	0.5	0	0	10	0	0	0	2	2		GREENE TAX COLLECTION DISTRICT
300204	GREENE	WAYNE TWP	CENTRAL GREENE S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		GREENE TAX COLLECTION DISTRICT
300205	GREENE	WAYNESBURG BORO	CENTRAL GREENE S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		GREENE TAX COLLECTION DISTRICT
300206	GREENE	WHITELEY TWP	CENTRAL GREENE S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		GREENE TAX COLLECTION DISTRICT
300301	GREENE	CLARKSVILLE BORO	JEFFERSON-MORGAN S D	1	0.5	0.5	0	0	5	5	0	0	2	2	2	GREENE TAX COLLECTION DISTRICT
300302	GREENE	JEFFERSON BORO	JEFFERSON-MORGAN S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	GREENE TAX COLLECTION DISTRICT
300303	GREENE	JEFFERSON TWP	JEFFERSON-MORGAN S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	GREENE TAX COLLECTION DISTRICT
300304	GREENE	MORGAN TWP	JEFFERSON-MORGAN S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	GREENE TAX COLLECTION DISTRICT
300305	GREENE	RICES LANDING BORO	JEFFERSON-MORGAN S D	1	0.5	0.5	0	0	5	5	0	0	2	2	2	GREENE TAX COLLECTION DISTRICT
300401	GREENE	DUNKARD TWP	SOUTHEASTERN GREENE S D	1	0.5	0.5	0	0	5	5	12000	0	2	2	2	GREENE TAX COLLECTION DISTRICT
300402	GREENE	GREENE TWP	SOUTHEASTERN GREENE S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	GREENE TAX COLLECTION DISTRICT
300403	GREENE	GREENSBORO BORO	SOUTHEASTERN GREENE S D	0	0.5	0.5	0	0	0	5	0	0	2		2	GREENE TAX COLLECTION DISTRICT
300404	GREENE	MONONGAHELA TWP	SOUTHEASTERN GREENE S D	1	0.5	0.5	0	0	5	5	0	0	2	2	2	GREENE TAX COLLECTION DISTRICT
300501	GREENE	ALEPPO TWP	WEST GREENE S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		GREENE TAX COLLECTION DISTRICT
300502	GREENE	CENTER TWP	WEST GREENE S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		GREENE TAX COLLECTION DISTRICT
300503	GREENE	FREEPORT TWP	WEST GREENE S D	1	0.5	0.5	0	0	0	0	0	0	2			GREENE TAX COLLECTION DISTRICT
300504	GREENE	GILMORE TWP	WEST GREENE S D	1	0.5	0.5	0	0	0	0	0	0	2			GREENE TAX COLLECTION DISTRICT
300505	GREENE	GRAY TWP	WEST GREENE S D	0	0.5	0.5	0	0	10	0	1000	0	2	2		GREENE TAX COLLECTION DISTRICT
300506	GREENE	JACKSON TWP	WEST GREENE S D	0	0.5	0.5	0	0	0	0	0	0	2			GREENE TAX COLLECTION DISTRICT
300507	GREENE	MORRIS TWP	WEST GREENE S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		GREENE TAX COLLECTION DISTRICT
300508	GREENE	RICHHILL TWP	WEST GREENE S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		GREENE TAX COLLECTION DISTRICT
300509	GREENE	SPRINGHILL TWP	WEST GREENE S D	1	0.5	0.5	0	0	0	0	0	0	2			GREENE TAX COLLECTION DISTRICT
310101	HUNTINGDON	BRADY TWP	HUNTINGDON AREA S D	0.5	0.5	1	0	0	5	5	0	0	6	0	0	HUNTINGDON TAX COLLECTION DISTRICT
310102	HUNTINGDON	HENDERSON TWP	HUNTINGDON AREA S D	0.5	0.5	1	0	0	47	5	12000	0	6	0	0	HUNTINGDON TAX COLLECTION DISTRICT
310103	HUNTINGDON	HUNTINGDON BORO	HUNTINGDON AREA S D	1	0.5	1	0	0	47	5	12000	0	6	6	6	HUNTINGDON TAX COLLECTION DISTRICT
310104	HUNTINGDON	JACKSON TWP	HUNTINGDON AREA S D	1	0.5	1	0	0	5	5	0	0	6	0	0	HUNTINGDON TAX COLLECTION DISTRICT
310105	HUNTINGDON	JUNIATA TWP	HUNTINGDON AREA S D	1	0.5	1	0	0	5	5	0	0	6	0	0	HUNTINGDON TAX COLLECTION DISTRICT
310106	HUNTINGDON	LINCOLN TWP	HUNTINGDON AREA S D	0	0.5	1	0	0	0	10	0	0	6		0	HUNTINGDON TAX COLLECTION DISTRICT
310107	HUNTINGDON	MARKLESBURG BORO	HUNTINGDON AREA S D	0.5	0.5	1	0	0	0	10	0	0	6		0	HUNTINGDON TAX COLLECTION DISTRICT
310108	HUNTINGDON	MILL CREEK BORO	HUNTINGDON AREA S D	0.5	0.5	1	0	0	5	5	0	0	6	0	0	HUNTINGDON TAX COLLECTION DISTRICT
310109	HUNTINGDON	MILLER TWP	HUNTINGDON AREA S D	0	0.5	1	0	0	0	10	0	0	6		0	HUNTINGDON TAX COLLECTION DISTRICT
310110	HUNTINGDON	ONEIDA TWP	HUNTINGDON AREA S D	0.5	0.5	1	0	0	5	5	0	0	6	0	0	HUNTINGDON TAX COLLECTION DISTRICT
310111	HUNTINGDON	PENN TWP	HUNTINGDON AREA S D	1	0.5	1	0	0	0	10	0	0	6		0	HUNTINGDON TAX COLLECTION DISTRICT
310112	HUNTINGDON	SMITHFIELD TWP	HUNTINGDON AREA S D	0.5	0.5	1	0	0	47	5	12000	0	6	0	0	HUNTINGDON TAX COLLECTION DISTRICT
310113	HUNTINGDON	WALKER TWP	HUNTINGDON AREA S D	0	0.5	1	0	0	47	5	12000	0	6	6	6	HUNTINGDON TAX COLLECTION DISTRICT
310201	HUNTINGDON	ALEXANDRIA BORO	JUNIATA VALLEY S D	0	0.5	1.25	0	0	0	0	0	0	6			HUNTINGDON TAX COLLECTION DISTRICT
310202	HUNTINGDON	BARREE TWP	JUNIATA VALLEY S D	0	0.5	1.25	0	0	0	0	0	0	6			HUNTINGDON TAX COLLECTION DISTRICT
310203	HUNTINGDON	LOGAN TWP	JUNIATA VALLEY S D	0	0.5	1.25	0	0	0	0	0	0	6			HUNTINGDON TAX COLLECTION DISTRICT
310204	HUNTINGDON	MORRIS TWP	JUNIATA VALLEY S D	0.5	0.5	1.25	0	0	0	0	0	0	6			HUNTINGDON TAX COLLECTION DISTRICT
310205	HUNTINGDON	PETERSBURG BORO	JUNIATA VALLEY S D	1	0.5	1.25	0	0	52	0	12000	0	6	236		HUNTINGDON TAX COLLECTION DISTRICT
310206	HUNTINGDON	PORTER TWP	JUNIATA VALLEY S D	1	0.5	1.25	0	0	52	0	12000	0	6	247		HUNTINGDON TAX COLLECTION DISTRICT
310207	HUNTINGDON	SPRUCE CREEK TWP	JUNIATA VALLEY S D	1	0.5	1.25	0	0	0	0	0	0	6			HUNTINGDON TAX COLLECTION DISTRICT
310208	HUNTINGDON	WEST TWP	JUNIATA VALLEY S D	1	0.5	1.25	0	0	0	0	0	0	6			HUNTINGDON TAX COLLECTION DISTRICT
310301	HUNTINGDON	MAPLETON BORO	MOUNT UNION AREA S D	0.5	0.5	0.5	0	0	0	0	0	0	6			HUNTINGDON TAX COLLECTION DISTRICT
310302	HUNTINGDON	MOUNT UNION BORO	MOUNT UNION AREA S D	1	0.5	0.5	0	0	52	0	12000	0	6	201		HUNTINGDON TAX COLLECTION DISTRICT
310303	HUNTINGDON	SHIRLEY TWP	MOUNT UNION AREA S D	0.5	0.5	0.5	0	0	10	0	0	0	6	271		HUNTINGDON TAX COLLECTION DISTRICT
310304	HUNTINGDON	SHIRLEYSBURG BORO	MOUNT UNION AREA S D	1	0.5	0.5	0	0	0	0	0	0	6			HUNTINGDON TAX COLLECTION DISTRICT
310305	HUNTINGDON	UNION TWP	MOUNT UNION AREA S D	0.5	0.5	0.5	0	0	0	0	0	0	6			HUNTINGDON TAX COLLECTION DISTRICT
310306	MIFFLIN	KISTLER BORO	MOUNT UNION AREA S D	1	0.5	0.5	0	0	30	0	12000	0	6	152		HUNTINGDON TAX COLLECTION DISTRICT
310307	MIFFLIN	NEWTON HAMILTON BORO	MOUNT UNION AREA S D	1	0.5	0.5	0	0	0	0	0	0	6			HUNTINGDON TAX COLLECTION DISTRICT
310308	MIFFLIN	WAYNE TWP	MOUNT UNION AREA S D	1	0.5	0.5	0	0	10	0	0	0	6	322		HUNTINGDON TAX COLLECTION DISTRICT
310401	HUNTINGDON	CASS TWP	SOUTHERN HUNTINGDON CO	0.5	0.5	0.5	0	0	0	0	0	0	6			HUNTINGDON TAX COLLECTION DISTRICT
310402	HUNTINGDON	CASSVILLE BORO	SOUTHERN HUNTINGDON CO	0.5	0.5	0.5	0	0	0	0	0	0	6			HUNTINGDON TAX COLLECTION DISTRICT
310403	HUNTINGDON	CLAY TWP	SOUTHERN HUNTINGDON CO	1	0.5	0.5	0	0	0	0	0	0	6			HUNTINGDON TAX COLLECTION DISTRICT
310404	HUNTINGDON	CROMWELL TWP	SOUTHERN HUNTINGDON CO	0	0.5	0.5	0	0	0	0	0	0	6			HUNTINGDON TAX COLLECTION DISTRICT
310405	HUNTINGDON	DUBLIN TWP	SOUTHERN HUNTINGDON CO	1	0.5	0.5	0	0	0	0	0	0	6			HUNTINGDON TAX COLLECTION DISTRICT
310406	HUNTINGDON	ORBISONIA BORO	SOUTHERN HUNTINGDON CO	0.5	0.5	0.5	0	0	10	0	0	0	6	226		HUNTINGDON TAX COLLECTION DISTRICT
310407	HUNTINGDON	ROCKHILL BORO	SOUTHERN HUNTINGDON CO	0.5	0.5	0.5	0	0	10	0	0	0	6	257		HUNTINGDON TAX COLLECTION DISTRICT
310408	HUNTINGDON	SALTILLO BORO	SOUTHERN HUNTINGDON CO	1	0.5	0.5	0	0	0	0	0	0	6			HUNTINGDON TAX COLLECTION DISTRICT
310409	HUNTINGDON	SHADE GAP BORO	SOUTHERN HUNTINGDON CO	1	0.5	0.5	0	0	0	0	0	0	6			HUNTINGDON TAX COLLECTION DISTRICT
310410	HUNTINGDON	SPRINGFIELD TWP	SOUTHERN HUNTINGDON CO	1	0.5	0.5	0	0	0	0	0	0	6			HUNTINGDON TAX COLLECTION DISTRICT
310411	HUNTINGDON	TELL TWP	SOUTHERN HUNTINGDON CO	0.5	0.5	0.5	0	0	0	0	0	0	6			HUNTINGDON TAX COLLECTION DISTRICT
310412	HUNTINGDON	THREE SPRINGS BORO	SOUTHERN HUNTINGDON CO	0.5	0.5	0.5	0	0	0	0	0	0	6			HUNTINGDON TAX COLLECTION DISTRICT
320101	INDIANA	BLACK LICK TWP	RIVER VALLEY SD	0.5	0.5	0.75	0	0	47	5	12000	0	0	0	0	INDIANA TAX COLLECTION DISTRICT
320102	INDIANA	BLAIRSVILLE BORO	RIVER VALLEY SD	1	0.5	0.75	0	0	47	5	12000	0	0	0	0	INDIANA TAX COLLECTION DISTRICT
320103	INDIANA	BURRELL TWP	RIVER VALLEY SD	0.5	0.5	0.75	0	0	47	5	12000	0	0	0	0	INDIANA TAX COLLECTION DISTRICT
320104	INDIANA	CONEMAUGH TWP	RIVER VALLEY SD	0.5	0.5	0.75	0	0	47	5	12000	0	0	0	0	INDIANA TAX COLLECTION DISTRICT
320105	INDIANA	SALTSBURG BORO	RIVER VALLEY SD	1	0.5	0.75	0	0	5	5	0	0	0	0	0	INDIANA TAX COLLECTION DISTRICT
320106	INDIANA	YOUNG TWP	RIVER VALLEY SD	0.5	0.5	0.75	0	0	47	5	12000	0	0	0	0	INDIANA TAX COLLECTION DISTRICT
320107	WESTMORELAND	LOYALHANNA TWP	RIVER VALLEY SD	0	0.5	0.75	0	0	47	5	12000	0	0	176	0	INDIANA TAX COLLECTION DISTRICT
320201	INDIANA	CENTER TWP	HOMER-CENTER S D	1	0.5	0.9	0	0	47	5	12000	0	0	0	0	INDIANA TAX COLLECTION DISTRICT
320202	INDIANA	HOMER CITY BORO	HOMER-CENTER S D	0.5	0.5	0.9	0	0	47	5	12000	0	0	0	0	INDIANA TAX COLLECTION DISTRICT
320301	INDIANA	ARMSTRONG TWP	INDIANA AREA S D	1	0.51	0.75	0	0	10	0	1000	0	0	0		INDIANA TAX COLLECTION DISTRICT
320302	INDIANA	INDIANA BORO	INDIANA AREA S D	1	0.5	0.75	0	0	52	0	12000	0	0	0		INDIANA TAX COLLECTION DISTRICT
320303	INDIANA	SHELOCTA BORO	INDIANA AREA S D	0	0.5	0.75	0	0	0	0	0	0	0			INDIANA TAX COLLECTION DISTRICT
320304	INDIANA	WHITE TWP	INDIANA AREA S D	0.5	0.5	0.75	0	0	52	0	12000	0	0	0		INDIANA TAX COLLECTION DISTRICT
320401	INDIANA	CANOE TWP	MARION CENTER AREA S D	1	0.5	0.85	0	0	0	0	0	0	0			INDIANA TAX COLLECTION DISTRICT
320402	INDIANA	CREEKSIDE BORO	MARION CENTER AREA S D	0	0.5	0.85	0	0	0	0	0	0	0			INDIANA TAX COLLECTION DISTRICT
320403	INDIANA	EAST MAHONING TWP	MARION CENTER AREA S D	0.5	0.5	0.85	0	0	52	0	12000	0	0	0		INDIANA TAX COLLECTION DISTRICT
320404	INDIANA	ERNEST BORO	MARION CENTER AREA S D	0.5	0.5	0.85	0	0	0	0	0	0	0			INDIANA TAX COLLECTION DISTRICT
320405	INDIANA	GRANT TWP	MARION CENTER AREA S D	0.5	0.5	0.85	0	0	0	0	0	0	0			INDIANA TAX COLLECTION DISTRICT
320406	INDIANA	MARION CENTER BORO	MARION CENTER AREA S D	0.5	0.5	0.85	0	0	52	0	12000	0	0	0		INDIANA TAX COLLECTION DISTRICT
320407	INDIANA	PLUMVILLE BORO	MARION CENTER AREA S D	0.5	0.5	0.85	0	0	0	0	0	0	0			INDIANA TAX COLLECTION DISTRICT
320408	INDIANA	RAYNE TWP	MARION CENTER AREA S D	0.5	0.5	0.85	0	0	52	0	12000	0	0	0		INDIANA TAX COLLECTION DISTRICT
320409	INDIANA	SOUTH MAHONING TWP	MARION CENTER AREA S D	0.5	0.5	0.85	0	0	0	0	0	0	0			INDIANA TAX COLLECTION DISTRICT
320410	INDIANA	WASHINGTON TWP	MARION CENTER AREA S D	0	0.5	0.85	0	0	0	0	0	0	0			INDIANA TAX COLLECTION DISTRICT
320501	INDIANA	CHERRYHILL TWP	PENNS MANOR AREA S D	0.5	0.5	0.75	0	0	0	0	0	0	0			INDIANA TAX COLLECTION DISTRICT
320502	INDIANA	CLYMER BORO	PENNS MANOR AREA S D	0	0.5	0.75	0	0	52	0	12000	0	0	0		INDIANA TAX COLLECTION DISTRICT
320503	INDIANA	PINE TWP	PENNS MANOR AREA S D	0	0.5	0.75	0	0	10	0	0	0	0	53		INDIANA TAX COLLECTION DISTRICT
320601	CLEARFIELD	BELL TWP	PURCHASE LINE S D	0.5	0.5	0.7	0	0	0	10	0	0	0		28	INDIANA TAX COLLECTION DISTRICT
320602	CLEARFIELD	BURNSIDE BORO	PURCHASE LINE S D	1	0.5	0.7	0	0	5	5	0	0	0	42	43	INDIANA TAX COLLECTION DISTRICT
320603	CLEARFIELD	MAHAFFEY BORO	PURCHASE LINE S D	1	0.5	0.7	0	0	0	10	0	0	0		181	INDIANA TAX COLLECTION DISTRICT
320604	CLEARFIELD	NEW WASHINGTON BORO	PURCHASE LINE S D	0	0.5	0.7	0	0	0	10	0	0	0		212	INDIANA TAX COLLECTION DISTRICT
320605	CLEARFIELD	NEWBURG BORO	PURCHASE LINE S D	0	0.5	0.7	0	0	0	10	0	0	0		213	INDIANA TAX COLLECTION DISTRICT
320606	INDIANA	GLEN CAMPBELL BORO	PURCHASE LINE S D	0.5	0.5	0.7	0	0	0	10	0	0	0		123	INDIANA TAX COLLECTION DISTRICT
320607	INDIANA	GREEN TWP	PURCHASE LINE S D	1	0.5	0.7	0	0	5	5	0	0	0	132	133	INDIANA TAX COLLECTION DISTRICT
320608	INDIANA	MONTGOMERY TWP	PURCHASE LINE S D	0	0.5	0.7	0	0	5	5	0	0	0	197	198	INDIANA TAX COLLECTION DISTRICT
320701	INDIANA	ARMAGH BORO	UNITED S D	0	0.5	0.85	0	0	5	5	0	0	0	15	16	INDIANA TAX COLLECTION DISTRICT
320702	INDIANA	BRUSH VALLEY TWP	UNITED S D	0.5	0.5	0.85	0	0	5	5	2000	0	0	38	39	INDIANA TAX COLLECTION DISTRICT
320703	INDIANA	BUFFINGTON TWP	UNITED S D	0.5	0.5	0.85	0	0	47	5	12000	0	0	40	41	INDIANA TAX COLLECTION DISTRICT
320704	INDIANA	EAST WHEATFIELD TWP	UNITED S D	0.5	0.5	0.85	0	0	47	5	12000	0	0	0	0	INDIANA TAX COLLECTION DISTRICT
320705	INDIANA	WEST WHEATFIELD TWP	UNITED S D	0	0.5	0.85	0	0	47	5	12000	0	0	0	0	INDIANA TAX COLLECTION DISTRICT
330101	ELK	HORTON TWP	BROCKWAY AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	JEFFERSON TAX COLLECTION DISTRICT
330102	JEFFERSON	BROCKWAY BORO	BROCKWAY AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	JEFFERSON TAX COLLECTION DISTRICT
330103	JEFFERSON	POLK TWP	BROCKWAY AREA S D	1	0.5	0.5	0	0	0	10	0	0	0		0	JEFFERSON TAX COLLECTION DISTRICT
330104	JEFFERSON	SNYDER TWP	BROCKWAY AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	JEFFERSON TAX COLLECTION DISTRICT
330105	JEFFERSON	WASHINGTON TWP	BROCKWAY AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	JEFFERSON TAX COLLECTION DISTRICT
330201	JEFFERSON	BARNETT TWP	BROOKVILLE AREA S D	1	0.5	0.5	0	0	0	10	0	0	0		0	JEFFERSON TAX COLLECTION DISTRICT
330202	JEFFERSON	BEAVER TWP	BROOKVILLE AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	JEFFERSON TAX COLLECTION DISTRICT
330203	JEFFERSON	BROOKVILLE BORO	BROOKVILLE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	JEFFERSON TAX COLLECTION DISTRICT
330204	JEFFERSON	CLOVER TWP	BROOKVILLE AREA S D	1	0.5	0.5	0	0	0	10	0	0	0		0	JEFFERSON TAX COLLECTION DISTRICT
330205	JEFFERSON	ELDRED TWP	BROOKVILLE AREA S D	1	0.5	0.5	0	0	0	10	0	0	0		0	JEFFERSON TAX COLLECTION DISTRICT
330206	JEFFERSON	HEATH TWP	BROOKVILLE AREA S D	1	0.5	0.5	0	0	0	10	0	0	0		0	JEFFERSON TAX COLLECTION DISTRICT
330207	JEFFERSON	KNOX TWP	BROOKVILLE AREA S D	1	0.5	0.5	0	0	0	10	0	0	0		0	JEFFERSON TAX COLLECTION DISTRICT
330208	JEFFERSON	PINE CREEK TWP	BROOKVILLE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	JEFFERSON TAX COLLECTION DISTRICT
330209	JEFFERSON	ROSE TWP	BROOKVILLE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	JEFFERSON TAX COLLECTION DISTRICT
330210	JEFFERSON	SUMMERVILLE BORO	BROOKVILLE AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	JEFFERSON TAX COLLECTION DISTRICT
330211	JEFFERSON	WARSAW TWP	BROOKVILLE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	JEFFERSON TAX COLLECTION DISTRICT
330301	INDIANA	BANKS TWP	PUNXSUTAWNEY AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			JEFFERSON TAX COLLECTION DISTRICT
330302	INDIANA	CANOE TWP	PUNXSUTAWNEY AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			JEFFERSON TAX COLLECTION DISTRICT
330303	INDIANA	NORTH MAHONING TWP	PUNXSUTAWNEY AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			JEFFERSON TAX COLLECTION DISTRICT
330304	JEFFERSON	BELL TWP	PUNXSUTAWNEY AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			JEFFERSON TAX COLLECTION DISTRICT
330305	JEFFERSON	BIG RUN BORO	PUNXSUTAWNEY AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		JEFFERSON TAX COLLECTION DISTRICT
330306	JEFFERSON	GASKILL TWP	PUNXSUTAWNEY AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			JEFFERSON TAX COLLECTION DISTRICT
330307	JEFFERSON	HENDERSON TWP	PUNXSUTAWNEY AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			JEFFERSON TAX COLLECTION DISTRICT
330308	JEFFERSON	MCCALMONT TWP	PUNXSUTAWNEY AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		JEFFERSON TAX COLLECTION DISTRICT
330309	JEFFERSON	OLIVER TWP	PUNXSUTAWNEY AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		JEFFERSON TAX COLLECTION DISTRICT
330310	JEFFERSON	PERRY TWP	PUNXSUTAWNEY AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		JEFFERSON TAX COLLECTION DISTRICT
330311	JEFFERSON	PORTER TWP	PUNXSUTAWNEY AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			JEFFERSON TAX COLLECTION DISTRICT
330312	JEFFERSON	PUNXSUTAWNEY BORO	PUNXSUTAWNEY AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	248		JEFFERSON TAX COLLECTION DISTRICT
330313	JEFFERSON	RINGGOLD TWP	PUNXSUTAWNEY AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		JEFFERSON TAX COLLECTION DISTRICT
330314	JEFFERSON	TIMBLIN BORO	PUNXSUTAWNEY AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			JEFFERSON TAX COLLECTION DISTRICT
330315	JEFFERSON	WORTHVILLE BORO	PUNXSUTAWNEY AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			JEFFERSON TAX COLLECTION DISTRICT
330316	JEFFERSON	YOUNG TWP	PUNXSUTAWNEY AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		JEFFERSON TAX COLLECTION DISTRICT
340101	JUNIATA	BEALE TWP	JUNIATA COUNTY S D	0	0.5	0.5	0	0	0	0	0	0	6			JUNIATA TAX COLLECTION DISTRICT
340102	JUNIATA	DELAWARE TWP	JUNIATA COUNTY S D	0	0.5	0.5	0	0	52	0	12000	0	6	6		JUNIATA TAX COLLECTION DISTRICT
340103	JUNIATA	FAYETTE TWP	JUNIATA COUNTY S D	0	0.5	0.5	0	0	0	0	0	0	6			JUNIATA TAX COLLECTION DISTRICT
340104	JUNIATA	FERMANAGH TWP	JUNIATA COUNTY S D	0	0.5	0.5	0	0	52	0	12000	0	6	6		JUNIATA TAX COLLECTION DISTRICT
340105	JUNIATA	LACK TWP	JUNIATA COUNTY S D	1	0.5	0.5	0	0	0	0	0	0	6			JUNIATA TAX COLLECTION DISTRICT
340106	JUNIATA	MIFFLIN BORO	JUNIATA COUNTY S D	1	0.5	0.5	0	0	0	0	0	0	6			JUNIATA TAX COLLECTION DISTRICT
340107	JUNIATA	MIFFLINTOWN BORO	JUNIATA COUNTY S D	1	0.5	0.5	0	0	0	0	0	0	6			JUNIATA TAX COLLECTION DISTRICT
340108	JUNIATA	MILFORD TWP	JUNIATA COUNTY S D	1	0.5	0.5	0	0	0	0	0	0	6			JUNIATA TAX COLLECTION DISTRICT
340109	JUNIATA	MONROE TWP	JUNIATA COUNTY S D	1	0.5	0.5	0	0	0	0	0	0	6			JUNIATA TAX COLLECTION DISTRICT
340110	JUNIATA	PORT ROYAL BORO	JUNIATA COUNTY S D	0	0.5	0.5	0	0	0	0	0	0	6			JUNIATA TAX COLLECTION DISTRICT
340111	JUNIATA	SPRUCE HILL TWP	JUNIATA COUNTY S D	0	0.5	0.5	0	0	0	0	0	0	6			JUNIATA TAX COLLECTION DISTRICT
340112	JUNIATA	SUSQUEHANNA TWP	JUNIATA COUNTY S D	0	0.5	0.5	0	0	52	0	12000	0	6	6		JUNIATA TAX COLLECTION DISTRICT
340113	JUNIATA	THOMPSONTOWN BORO	JUNIATA COUNTY S D	0	0.5	0.5	0	0	0	0	0	0	6			JUNIATA TAX COLLECTION DISTRICT
340114	JUNIATA	TURBETT TWP	JUNIATA COUNTY S D	0	0.5	0.5	0	0	0	0	0	0	6			JUNIATA TAX COLLECTION DISTRICT
340115	JUNIATA	TUSCARORA TWP	JUNIATA COUNTY S D	1	0.5	0.5	0	0	0	0	0	0	6			JUNIATA TAX COLLECTION DISTRICT
340116	JUNIATA	WALKER TWP	JUNIATA COUNTY S D	1	0.5	0.5	0	0	52	0	12000	0	6	6		JUNIATA TAX COLLECTION DISTRICT
350101	LACKAWANNA	WAVERLY TWP	ABINGTON HEIGHTS S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	LACKAWANNA TAX COLLECTION DISTRICT
350102	LACKAWANNA	CLARKS GREEN BORO	ABINGTON HEIGHTS S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	56	57	LACKAWANNA TAX COLLECTION DISTRICT
350103	LACKAWANNA	CLARKS SUMMIT BORO	ABINGTON HEIGHTS S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LACKAWANNA TAX COLLECTION DISTRICT
350104	LACKAWANNA	GLENBURN TWP	ABINGTON HEIGHTS S D	1	0.5	0.5	0	0	0	10	0	0	0		0	LACKAWANNA TAX COLLECTION DISTRICT
350105	LACKAWANNA	NEWTON TWP	ABINGTON HEIGHTS S D	1	0.5	0.5	0	0	47	5	12000	0	0	216	217	LACKAWANNA TAX COLLECTION DISTRICT
350106	LACKAWANNA	NORTH ABINGTON TWP	ABINGTON HEIGHTS S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LACKAWANNA TAX COLLECTION DISTRICT
350107	LACKAWANNA	RANSOM TWP	ABINGTON HEIGHTS S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	LACKAWANNA TAX COLLECTION DISTRICT
350108	LACKAWANNA	SOUTH ABINGTON TWP	ABINGTON HEIGHTS S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LACKAWANNA TAX COLLECTION DISTRICT
350201	LACKAWANNA	CARBONDALE CITY	CARBONDALE AREA S D	1	2	0.5	0	0	47	5	12000	0	0	0	0	LACKAWANNA TAX COLLECTION DISTRICT
350202	LACKAWANNA	FELL TWP	CARBONDALE AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	106	LACKAWANNA TAX COLLECTION DISTRICT
350301	LACKAWANNA	DUNMORE BORO	DUNMORE S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LACKAWANNA TAX COLLECTION DISTRICT
350401	LACKAWANNA	CARBONDALE TWP	LAKELAND S D	0	0.5	0.5	0	0	0	10	0	0	0		0	LACKAWANNA TAX COLLECTION DISTRICT
350402	LACKAWANNA	GREENFIELD TWP	LAKELAND S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	LACKAWANNA TAX COLLECTION DISTRICT
350403	LACKAWANNA	JERMYN BORO	LAKELAND S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LACKAWANNA TAX COLLECTION DISTRICT
350404	LACKAWANNA	MAYFIELD BORO	LAKELAND S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	LACKAWANNA TAX COLLECTION DISTRICT
350405	LACKAWANNA	SCOTT TWP	LAKELAND S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LACKAWANNA TAX COLLECTION DISTRICT
350501	LACKAWANNA	DICKSON CITY BORO	MID VALLEY S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	LACKAWANNA TAX COLLECTION DISTRICT
350502	LACKAWANNA	OLYPHANT BORO	MID VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LACKAWANNA TAX COLLECTION DISTRICT
350503	LACKAWANNA	THROOP BORO	MID VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LACKAWANNA TAX COLLECTION DISTRICT
350601	LACKAWANNA	CLIFTON TWP	NORTH POCONO S D	0	0.5	0.5	0	0	0	0	0	0	0			LACKAWANNA TAX COLLECTION DISTRICT
350602	LACKAWANNA	COVINGTON TWP	NORTH POCONO S D	1	0.5	0.5	12000	0	52	0	12000	0	0	0		LACKAWANNA TAX COLLECTION DISTRICT
350603	LACKAWANNA	ELMHURST TWP	NORTH POCONO S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		LACKAWANNA TAX COLLECTION DISTRICT
350604	LACKAWANNA	JEFFERSON TWP	NORTH POCONO S D	0	0.5	0.5	0	0	0	0	0	0	0			LACKAWANNA TAX COLLECTION DISTRICT
350605	LACKAWANNA	MADISON TWP	NORTH POCONO S D	0.5	0.5	0.5	0	0	0	0	0	0	0			LACKAWANNA TAX COLLECTION DISTRICT
350606	LACKAWANNA	MOSCOW BORO	NORTH POCONO S D	0.5	0.5	0.5	0	0	52	0	12000	0	0	0		LACKAWANNA TAX COLLECTION DISTRICT
350607	LACKAWANNA	ROARING BROOK TWP	NORTH POCONO S D	0.5	0.5	0.5	0	0	0	0	0	0	0			LACKAWANNA TAX COLLECTION DISTRICT
350608	LACKAWANNA	SPRING BROOK TWP	NORTH POCONO S D	0.5	0.5	0.5	5000	0	0	0	0	0	0			LACKAWANNA TAX COLLECTION DISTRICT
350609	LACKAWANNA	THORNHURST TWP	NORTH POCONO S D	0.5	0.5	0.5	0	0	0	0	0	0	0			LACKAWANNA TAX COLLECTION DISTRICT
350610	WAYNE	LEHIGH TWP	NORTH POCONO S D	0.5	0.5	0.5	0	0	0	0	0	0	0			LACKAWANNA TAX COLLECTION DISTRICT
350701	LACKAWANNA	OLD FORGE BORO	OLD FORGE S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	53	LACKAWANNA TAX COLLECTION DISTRICT
350801	LACKAWANNA	MOOSIC BORO	RIVERSIDE S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LACKAWANNA TAX COLLECTION DISTRICT
350802	LACKAWANNA	TAYLOR BORO	RIVERSIDE S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LACKAWANNA TAX COLLECTION DISTRICT
350901	LACKAWANNA	SCRANTON CITY	SCRANTON S D	1	2.4	1	0	0	151	5	15600	0	0	266	266	LACKAWANNA TAX COLLECTION DISTRICT
351001	LACKAWANNA	ARCHBALD BORO	VALLEY VIEW S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	LACKAWANNA TAX COLLECTION DISTRICT
351002	LACKAWANNA	BLAKELY BORO	VALLEY VIEW S D	0.5	0.5	0.5	0	0	47	5	12000	12000	0	0	33	LACKAWANNA TAX COLLECTION DISTRICT
351003	LACKAWANNA	JESSUP BORO	VALLEY VIEW S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	148	LACKAWANNA TAX COLLECTION DISTRICT
360101	LANCASTER	ADAMSTOWN BORO	COCALICO S D	1	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
360102	LANCASTER	DENVER BORO	COCALICO S D	1	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
360103	LANCASTER	EAST COCALICO TWP	COCALICO S D	1	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
360104	LANCASTER	WEST COCALICO TWP	COCALICO S D	0.5	0.5	0.5	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
360201	LANCASTER	COLUMBIA BORO	COLUMBIA BORO S D	0	0.5	0.5	0	0	47	5	12000	12000	3	3	3	LANCASTER TAX COLLECTION DISTRICT
360301	LANCASTER	EAST LAMPETER TWP	CONESTOGA VALLEY S D	1	0.5	0.5	0	0	42	10	12000	12000	3	3	3	LANCASTER TAX COLLECTION DISTRICT
360302	LANCASTER	UPPER LEACOCK TWP	CONESTOGA VALLEY S D	1	0.5	0.5	12000	0	42	10	12000	12000	3	3	3	LANCASTER TAX COLLECTION DISTRICT
360303	LANCASTER	WEST EARL TWP	CONESTOGA VALLEY S D	1	0.5	0.5	0	0	42	10	12000	12000	3	3	3	LANCASTER TAX COLLECTION DISTRICT
360399	LANCASTER	LANCASTER CITY	CONESTOGA VALLEY S D	1	1.3	0.5	0	0	47	5	12000	12000	3	3	3	LANCASTER TAX COLLECTION DISTRICT
360401	LANCASTER	EAST DONEGAL TWP	DONEGAL S D	1	0.5	0.5	0	0	47	5	12000	0	3	3	3	LANCASTER TAX COLLECTION DISTRICT
360402	LANCASTER	MARIETTA BORO	DONEGAL S D	0	0.5	0.5	0	0	5	5	0	0	3	185	186	LANCASTER TAX COLLECTION DISTRICT
360403	LANCASTER	MOUNT JOY BORO	DONEGAL S D	1	0.5	0.5	0	0	47	5	12000	0	3	3	3	LANCASTER TAX COLLECTION DISTRICT
360404	LANCASTER	MT JOY TWP	DONEGAL S D	1	0.5	0.5	0	0	47	5	12000	0	3	3	203	LANCASTER TAX COLLECTION DISTRICT
360501	LANCASTER	BRECKNOCK TWP	EASTERN LANCASTER CO SD	0	0.5	0.5	0	0	42	10	12000	0	3	3	3	LANCASTER TAX COLLECTION DISTRICT
360502	LANCASTER	CAERNARVON TWP	EASTERN LANCASTER CO SD	1	0.5	0.5	0	0	0	10	0	0	3		3	LANCASTER TAX COLLECTION DISTRICT
360503	LANCASTER	EARL TWP	EASTERN LANCASTER CO SD	0	0.5	0.5	0	0	42	10	12000	0	3	3	3	LANCASTER TAX COLLECTION DISTRICT
360504	LANCASTER	EAST EARL TWP	EASTERN LANCASTER CO SD	1	0.5	0.5	0	0	42	10	12000	0	3	3	3	LANCASTER TAX COLLECTION DISTRICT
360505	LANCASTER	NEW HOLLAND BORO	EASTERN LANCASTER CO SD	1	0.5	0.5	0	0	42	10	12000	0	3	3	3	LANCASTER TAX COLLECTION DISTRICT
360506	LANCASTER	TERRE HILL BORO	EASTERN LANCASTER CO SD	1	0.5	0.5	0	0	0	10	0	0	3		3	LANCASTER TAX COLLECTION DISTRICT
360601	LANCASTER	CONOY TWP	ELIZABETHTOWN AREA S D	0	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
360602	LANCASTER	ELIZABETHTOWN BORO	ELIZABETHTOWN AREA S D	1	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
360603	LANCASTER	MT JOY TWP	ELIZABETHTOWN AREA S D	1	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
360604	LANCASTER	WEST DONEGAL TWP	ELIZABETHTOWN AREA S D	1	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
360701	LANCASTER	AKRON BORO	EPHRATA AREA S D	0	0.5	0.5	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
360702	LANCASTER	CLAY TWP	EPHRATA AREA S D	0	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
360703	LANCASTER	EPHRATA BORO	EPHRATA AREA S D	1	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
360704	LANCASTER	EPHRATA TWP	EPHRATA AREA S D	0	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
360801	LANCASTER	EAST HEMPFIELD TWP	HEMPFIELD S D	1	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
360802	LANCASTER	EAST PETERSBURG BORO	HEMPFIELD S D	0	0.5	0.5	0	0	52	0	12000	0	3	89		LANCASTER TAX COLLECTION DISTRICT
360803	LANCASTER	MOUNTVILLE BORO	HEMPFIELD S D	0	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
360804	LANCASTER	WEST HEMPFIELD TWP	HEMPFIELD S D	1	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
360901	LANCASTER	STRASBURG BORO	LAMPETER-STRASBG S D	1	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
360902	LANCASTER	STRASBURG TWP	LAMPETER-STRASBG S D	0	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
360903	LANCASTER	WEST LAMPETER TWP	LAMPETER-STRASBG S D	0	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
360999	LANCASTER	LANCASTER CITY	LAMPETER-STRASBG S D	1	1.3	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
361001	LANCASTER	LANCASTER CITY	LANCASTER S D	1	1.3	0.5	0	0	47	5	12000	0	3	3	3	LANCASTER TAX COLLECTION DISTRICT
361002	LANCASTER	LANCASTER TWP	LANCASTER S D	0	0.5	0.5	0	0	0	10	0	0	3		0	LANCASTER TAX COLLECTION DISTRICT
361101	LANCASTER	MANHEIM BORO	MANHEIM CENTRAL S D	1	0.5	0.5	0	12000	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
361102	LANCASTER	PENN TWP	MANHEIM CENTRAL S D	0	0.5	0.5	0	12000	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
361103	LANCASTER	RAPHO TWP	MANHEIM CENTRAL S D	1	0.5	0.5	0	12000	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
361201	LANCASTER	MANHEIM TWP	MANHEIM TWP S D	1	0.5	0.5	0	0	42	10	12000	12000	3	3	3	LANCASTER TAX COLLECTION DISTRICT
361301	CHESTER	ATGLEN BORO	OCTORARA AREA S D	0	0.5	0.5	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
361302	CHESTER	HIGHLAND TWP	OCTORARA AREA S D	0.5	1	0.5	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
361303	CHESTER	LONDONDERRY TWP	OCTORARA AREA S D	0	0.75	0.5	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
361304	CHESTER	PARKESBURG BORO	OCTORARA AREA S D	0	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
361305	CHESTER	WEST FALLOWFIELD TWP	OCTORARA AREA S D	0	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
361306	CHESTER	WEST SADSBURY TWP	OCTORARA AREA S D	0.5	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
361307	LANCASTER	CHRISTIANA BORO	OCTORARA AREA S D	0	0.5	0.5	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
361308	LANCASTER	SADSBURY TWP	OCTORARA AREA S D	0	0.5	0.5	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
361401	LANCASTER	CONESTOGA TWP	PENN MANOR S D	1	0.5	0.5	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
361402	LANCASTER	MANOR TWP	PENN MANOR S D	1	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
361403	LANCASTER	MARTIC TWP	PENN MANOR S D	0	0.5	0.5	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
361404	LANCASTER	MILLERSVILLE BORO	PENN MANOR S D	1	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
361405	LANCASTER	PEQUEA TWP	PENN MANOR S D	0	0.5	0.5	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
361501	LANCASTER	LEACOCK TWP	PEQUEA VALLEY S D	1	0.5	0.5	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
361502	LANCASTER	PARADISE TWP	PEQUEA VALLEY S D	1	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
361503	LANCASTER	SALISBURY TWP	PEQUEA VALLEY S D	1	0.5	0.5	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
361601	LANCASTER	BART TWP	SOLANCO S D	0	0.5	1.15	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
361602	LANCASTER	COLERAIN TWP	SOLANCO S D	0	0.5	1.15	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
361603	LANCASTER	DRUMORE TWP	SOLANCO S D	1	0.5	1.15	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
361604	LANCASTER	EAST DRUMORE TWP	SOLANCO S D	1	0.5	1.15	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
361605	LANCASTER	EDEN TWP	SOLANCO S D	0	0.5	1.15	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
361606	LANCASTER	FULTON TWP	SOLANCO S D	1	0.5	1.15	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
361607	LANCASTER	LITTLE BRITAIN TWP	SOLANCO S D	0	0.5	1.15	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
361608	LANCASTER	PROVIDENCE TWP	SOLANCO S D	1	0.5	1.15	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
361609	LANCASTER	QUARRYVILLE BORO	SOLANCO S D	1	0.5	1.15	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
361701	LANCASTER	ELIZABETH TWP	WARWICK S D	0	0.5	0.65	0	0	0	0	0	0	3			LANCASTER TAX COLLECTION DISTRICT
361702	LANCASTER	LITITZ BORO	WARWICK S D	1	0.5	0.65	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
361703	LANCASTER	WARWICK TWP	WARWICK S D	1	0.5	0.65	0	0	52	0	12000	0	3	3		LANCASTER TAX COLLECTION DISTRICT
370101	LAWRENCE	ELLPORT BORO	ELLWOOD CITY AREA S D	0	0.5	0.5	0	0	30	5	12000	1000	0	0	0	LAWRENCE TAX COLLECTION DISTRICT
370102	BEAVER / LAWRENCE	ELLWOOD CITY BORO	ELLWOOD CITY AREA S D	1	0.5	0.5	0	0	47	5	12000	1000	0	0	0	LAWRENCE TAX COLLECTION DISTRICT
370103	LAWRENCE	PERRY TWP	ELLWOOD CITY AREA S D	0.5	0.5	0.5	0	0	0	5	0	1000	0		0	LAWRENCE TAX COLLECTION DISTRICT
370104	LAWRENCE	WAMPUM BORO	ELLWOOD CITY AREA S D	0	0.5	0.5	0	0	47	5	12000	1000	0	0	0	LAWRENCE TAX COLLECTION DISTRICT
370105	LAWRENCE	WAYNE TWP	ELLWOOD CITY AREA S D	0.5	0.5	0.5	0	0	0	5	0	1000	0		0	LAWRENCE TAX COLLECTION DISTRICT
370201	LAWRENCE	HICKORY TWP	LAUREL S D	0	0.5	0.5	0	0	0	0	0	0	0			LAWRENCE TAX COLLECTION DISTRICT
370202	LAWRENCE	SCOTT TWP	LAUREL S D	0	0.5	0.5	0	0	0	0	0	0	0			LAWRENCE TAX COLLECTION DISTRICT
370203	LAWRENCE	SLIPPERY ROCK TWP	LAUREL S D	0	0.5	0.5	0	0	0	0	0	0	0			LAWRENCE TAX COLLECTION DISTRICT
370301	LAWRENCE	BESSEMER BORO	MOHAWK AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		LAWRENCE TAX COLLECTION DISTRICT
370302	LAWRENCE	LITTLE BEAVER TWP	MOHAWK AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			LAWRENCE TAX COLLECTION DISTRICT
370303	LAWRENCE	MAHONING TWP	MOHAWK AREA S D	1	0.5	0.5	0	0	10	0	0	0	0	0		LAWRENCE TAX COLLECTION DISTRICT
370304	LAWRENCE	NEW BEAVER BORO	MOHAWK AREA S D	1	0.5	0.5	0	0	40	0	12000	0	0	157		LAWRENCE TAX COLLECTION DISTRICT
370305	LAWRENCE	NORTH BEAVER TWP	MOHAWK AREA S D	1	0.5	0.5	0	0	10	0	0	0	0	0		LAWRENCE TAX COLLECTION DISTRICT
370306	LAWRENCE	S.N.P.J. BORO	MOHAWK AREA S D	1	0.5	0.5	0	0	10	0	0	0	0	260		LAWRENCE TAX COLLECTION DISTRICT
370307	LAWRENCE	WAMPUM BORO	MOHAWK AREA S D	0	0.5	0.5	0	0	47	0	12000	0	0	0		LAWRENCE TAX COLLECTION DISTRICT
370401	LAWRENCE	NESHANNOCK TWP	NESHANNOCK TWP S D	1	0.5	0.5	0	0	42	10	12000	0	0	0	0	LAWRENCE TAX COLLECTION DISTRICT
370501	LAWRENCE	NEW CASTLE CITY	NEW CASTLE AREA S D	1.271	1.575	0.5	0	0	52	0	12000	0	0	0		LAWRENCE TAX COLLECTION DISTRICT
370502	LAWRENCE	TAYLOR TWP	NEW CASTLE AREA S D	1	0.5	0.5	0	0	10	0	0	0	0	0		LAWRENCE TAX COLLECTION DISTRICT
370601	LAWRENCE	SHENANGO TWP	SHENANGO AREA S D	1	0.5	0.5	0	0	42	10	12000	0	0	0	0	LAWRENCE TAX COLLECTION DISTRICT
370701	LAWRENCE	MAHONING TWP	UNION AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	LAWRENCE TAX COLLECTION DISTRICT
370702	LAWRENCE	UNION TWP	UNION AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LAWRENCE TAX COLLECTION DISTRICT
370801	LAWRENCE	NEW WILMINGTON BORO	WILMINGTON AREA S D	1	0.5	0.5	0	0	42	10	12000	2000	0	0	0	LAWRENCE TAX COLLECTION DISTRICT
370802	LAWRENCE	PLAIN GROVE TWP	WILMINGTON AREA S D	0	0.5	0.5	0	0	0	10	0	2000	0		0	LAWRENCE TAX COLLECTION DISTRICT
370803	LAWRENCE	PULASKI TWP	WILMINGTON AREA S D	1	0.5	0.5	0	0	47	5	12000	2000	0	0	0	LAWRENCE TAX COLLECTION DISTRICT
370804	LAWRENCE	VOLANT BORO	WILMINGTON AREA S D	0	0.5	0.5	0	0	0	10	0	2000	0		0	LAWRENCE TAX COLLECTION DISTRICT
370805	LAWRENCE	WASHINGTON TWP	WILMINGTON AREA S D	1	0.5	0.5	0	0	0	10	0	2000	0		0	LAWRENCE TAX COLLECTION DISTRICT
370806	LAWRENCE	WILMINGTON TWP	WILMINGTON AREA S D	1	0.5	0.5	0	0	42	10	12000	2000	0	334	0	LAWRENCE TAX COLLECTION DISTRICT
370807	MERCER	WILMINGTON TWP	WILMINGTON AREA S D	1	0.5	0.5	0	0	0	10	0	2000	0		0	LAWRENCE TAX COLLECTION DISTRICT
380101	LEBANON	ANNVILLE TWP	ANNVILLE-CLEONA S D	0	0.5	0.9	0	0	52	0	12000	0	2	2		LEBANON TAX COLLECTION DISTRICT
380102	LEBANON	CLEONA BORO	ANNVILLE-CLEONA S D	0	0.5	0.9	0	0	52	0	12000	0	2	2		LEBANON TAX COLLECTION DISTRICT
380103	LEBANON	NORTH ANNVILLE TWP	ANNVILLE-CLEONA S D	1	0.5	0.9	0	0	0	0	0	0	2			LEBANON TAX COLLECTION DISTRICT
380104	LEBANON	SOUTH ANNVILLE TWP	ANNVILLE-CLEONA S D	0	0.5	0.9	0	0	0	0	0	0	2			LEBANON TAX COLLECTION DISTRICT
380201	LEBANON	CORNWALL BORO	CORNWALL-LEBANON S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		LEBANON TAX COLLECTION DISTRICT
380202	LEBANON	MT GRETNA BORO	CORNWALL-LEBANON S D	0	0.5	0.5	0	0	0	0	0	0	2			LEBANON TAX COLLECTION DISTRICT
380203	LEBANON	NORTH CORNWALL TWP	CORNWALL-LEBANON S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		LEBANON TAX COLLECTION DISTRICT
380204	LEBANON	NORTH LEBANON TWP	CORNWALL-LEBANON S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		LEBANON TAX COLLECTION DISTRICT
380205	LEBANON	SOUTH LEBANON TWP	CORNWALL-LEBANON S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		LEBANON TAX COLLECTION DISTRICT
380206	LEBANON	WEST CORNWALL TWP	CORNWALL-LEBANON S D	0	0.5	0.5	0	0	0	0	0	0	2			LEBANON TAX COLLECTION DISTRICT
380301	LEBANON	HEIDELBERG TWP	EASTERN LEBANON CO S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		LEBANON TAX COLLECTION DISTRICT
380302	LEBANON	JACKSON TWP	EASTERN LEBANON CO S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		LEBANON TAX COLLECTION DISTRICT
380303	LEBANON	MILLCREEK TWP	EASTERN LEBANON CO S D	0.5	0.5	0.5	0	0	52	0	12000	0	2	2		LEBANON TAX COLLECTION DISTRICT
380304	LEBANON	MYERSTOWN BORO	EASTERN LEBANON CO S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		LEBANON TAX COLLECTION DISTRICT
380305	LEBANON	RICHLAND BORO	EASTERN LEBANON CO S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		LEBANON TAX COLLECTION DISTRICT
380401	LEBANON	LEBANON CITY	LEBANON S D	0	1.4	0.5	0	0	47	5	12000	10000	2	2	2	LEBANON TAX COLLECTION DISTRICT
380402	LEBANON	WEST LEBANON TWP	LEBANON S D	0	0.5	0.5	0	0	47	5	12000	10000	2	326	327	LEBANON TAX COLLECTION DISTRICT
380501	LEBANON	BETHEL TWP	NORTHERN LEBANON S D	0	0.5	0.5	0	0	10	0	0	0	2	32		LEBANON TAX COLLECTION DISTRICT
380502	LEBANON	COLD SPRING TWP	NORTHERN LEBANON S D	0	0	1	0	0	0	0	0	0	2			LEBANON TAX COLLECTION DISTRICT
380503	LEBANON	EAST HANOVER TWP	NORTHERN LEBANON S D	0	0.5	0.5	0	0	26	0	12000	0	2	2		LEBANON TAX COLLECTION DISTRICT
380504	LEBANON	JONESTOWN BORO	NORTHERN LEBANON S D	1	0.5	0.5	0	0	0	0	0	0	2			LEBANON TAX COLLECTION DISTRICT
380505	LEBANON	SWATARA TWP	NORTHERN LEBANON S D	0.5	0.5	0.5	0	0	0	0	0	0	2			LEBANON TAX COLLECTION DISTRICT
380506	LEBANON	UNION TWP	NORTHERN LEBANON S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		LEBANON TAX COLLECTION DISTRICT
380601	LEBANON	NORTH LONDONDERRY TWP	PALMYRA AREA S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		LEBANON TAX COLLECTION DISTRICT
380602	LEBANON	PALMYRA BORO	PALMYRA AREA S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		LEBANON TAX COLLECTION DISTRICT
380603	LEBANON	SOUTH LONDONDERRY TWP	PALMYRA AREA S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		LEBANON TAX COLLECTION DISTRICT
390101	LEHIGH	ALLENTOWN CITY	ALLENTOWN CITY S D	1.28	1.475	0.5	0	0	47	5	12000	0	0	0	0	LEHIGH TAX COLLECTION DISTRICT
390201	LEHIGH	CATASAUQUA BORO	CATASAUQUA AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LEHIGH TAX COLLECTION DISTRICT
390202	LEHIGH	HANOVER TWP	CATASAUQUA AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LEHIGH TAX COLLECTION DISTRICT
390203	NORTHAMPTON	NORTH CATASAUQUA BORO	CATASAUQUA AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	LEHIGH TAX COLLECTION DISTRICT
390301	LEHIGH	ALBURTIS BORO	EAST PENN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		LEHIGH TAX COLLECTION DISTRICT
390302	LEHIGH	EMMAUS BORO	EAST PENN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		LEHIGH TAX COLLECTION DISTRICT
390303	LEHIGH	LOWER MACUNGIE TWP	EAST PENN S D	1	0.65	0.5	0	0	52	0	12000	0	0	0		LEHIGH TAX COLLECTION DISTRICT
390306	LEHIGH	MACUNGIE BORO	EAST PENN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		LEHIGH TAX COLLECTION DISTRICT
390307	LEHIGH	UPPER MILFORD TWP	EAST PENN S D	1	0.638	0.5	0	0	52	0	12000	0	0	0		LEHIGH TAX COLLECTION DISTRICT
390401	LEHIGH	SLATINGTON BORO	NORTHERN LEHIGH S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LEHIGH TAX COLLECTION DISTRICT
390402	LEHIGH	WASHINGTON TWP	NORTHERN LEHIGH S D	1	0.5	0.5	0	0	5	5	0	0	0	315	316	LEHIGH TAX COLLECTION DISTRICT
390403	NORTHAMPTON	WALNUTPORT BORO	NORTHERN LEHIGH S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LEHIGH TAX COLLECTION DISTRICT
390501	LEHIGH	HEIDELBERG TWP	NORTHWESTERN LEHIGH S D	1	0.675	0.5	0	0	0	10	0	0	0		0	LEHIGH TAX COLLECTION DISTRICT
390502	LEHIGH	LOWHILL TWP	NORTHWESTERN LEHIGH S D	1	0.5	0.5	0	0	0	10	0	0	0		0	LEHIGH TAX COLLECTION DISTRICT
390503	LEHIGH	LYNN TWP	NORTHWESTERN LEHIGH S D	1	0.5	0.5	0	0	0	10	0	0	0		0	LEHIGH TAX COLLECTION DISTRICT
390504	LEHIGH	WEISENBERG TWP	NORTHWESTERN LEHIGH S D	1	0.5	0.5	0	0	42	10	12000	0	0	0	0	LEHIGH TAX COLLECTION DISTRICT
390601	LEHIGH	NORTH WHITEHALL TWP	PARKLAND S D	1	0.65	0.5	0	0	47	5	12000	12000	0	0	0	LEHIGH TAX COLLECTION DISTRICT
390602	LEHIGH	SOUTH WHITEHALL TWP	PARKLAND S D	0.5	0.6	0.5	0	0	47	5	12000	12000	0	0	0	LEHIGH TAX COLLECTION DISTRICT
390603	LEHIGH	UPPER MACUNGIE TWP	PARKLAND S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	LEHIGH TAX COLLECTION DISTRICT
390699	LEHIGH	ALLENTOWN CITY	PARKLAND S D	1.28	1.475	0.5	0	0	47	5	12000	12000	0	0	0	LEHIGH TAX COLLECTION DISTRICT
390701	LEHIGH	SALISBURY TWP	SALISBURY TWP S D	1	0.5	0.5	0	0	42	10	12000	0	0	0	0	LEHIGH TAX COLLECTION DISTRICT
390801	LEHIGH	COOPERSBURG BORO	SOUTHERN LEHIGH S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	LEHIGH TAX COLLECTION DISTRICT
390802	LEHIGH	LOWER MILFORD TWP	SOUTHERN LEHIGH S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	LEHIGH TAX COLLECTION DISTRICT
390803	LEHIGH	UPPER SAUCON TWP	SOUTHERN LEHIGH S D	1	0.6	0.5	0	0	47	5	12000	12000	0	0	0	LEHIGH TAX COLLECTION DISTRICT
390901	LEHIGH	COPLAY BORO	WHITEHALL-COPLAY S D	1	0.5	0.5	0	0	5	5	0	12000	0	70	0	LEHIGH TAX COLLECTION DISTRICT
390902	LEHIGH	WHITEHALL TWP	WHITEHALL-COPLAY S D	1	1	0.5	0	0	47	5	12000	12000	0	0	0	LEHIGH TAX COLLECTION DISTRICT
400101	LUZERNE	DENNISON TWP	CRESTWOOD S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400102	LUZERNE	DORRANCE TWP	CRESTWOOD S D	0.5	0.5	0.5	10000	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400103	LUZERNE	FAIRVIEW TWP	CRESTWOOD S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400104	LUZERNE	NUANGOLA BORO	CRESTWOOD S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400105	LUZERNE	PENN LAKE PARK BORO	CRESTWOOD S D	0.5	0.5	0.5	0	0	0	10	0	0	0		0	LUZERNE TAX COLLECTION DISTRICT
400106	LUZERNE	RICE TWP	CRESTWOOD S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400107	LUZERNE	SLOCUM TWP	CRESTWOOD S D	0	0.5	0.5	0	0	5	5	0	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400108	LUZERNE	WHITE HAVEN BORO	CRESTWOOD S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400109	LUZERNE	WRIGHT TWP	CRESTWOOD S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400201	LUZERNE	DALLAS BORO	DALLAS S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	53	LUZERNE TAX COLLECTION DISTRICT
400202	LUZERNE	DALLAS TWP	DALLAS S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	53	LUZERNE TAX COLLECTION DISTRICT
400203	LUZERNE	FRANKLIN TWP	DALLAS S D	1	0.5	0.5	0	0	5	5	0	0	0	0	53	LUZERNE TAX COLLECTION DISTRICT
400204	LUZERNE	KINGSTON TWP	DALLAS S D	1	1.34	0.5	0	0	42	10	12000	0	0	0	53	LUZERNE TAX COLLECTION DISTRICT
400301	LUZERNE	CONYNGHAM TWP	GREATER NANTICOKE A S D	1	0.5	0.5	0	0	5	5	0	4000	0	0	65	LUZERNE TAX COLLECTION DISTRICT
400302	LUZERNE	NANTICOKE CITY	GREATER NANTICOKE A S D	1	1.75	0.5	0	0	47	5	12000	4000	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400303	LUZERNE	NEWPORT TWP	GREATER NANTICOKE A S D	0.5	0.5	0.5	0	0	47	5	12000	4000	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400304	LUZERNE	PLYMOUTH TWP	GREATER NANTICOKE A S D	1	1.5	0.5	0	0	47	5	12000	4000	0	244	245	LUZERNE TAX COLLECTION DISTRICT
400401	LUZERNE	ASHLEY BORO	HANOVER AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400402	LUZERNE	HANOVER TWP	HANOVER AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400403	LUZERNE	SUGAR NOTCH BORO	HANOVER AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400404	LUZERNE	WARRIOR RUN BORO	HANOVER AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400501	CARBON	BANKS TWP	HAZLETON AREA S D	1	0.5	1	0	0	52	0	12000	0	0	0		LUZERNE TAX COLLECTION DISTRICT
400502	CARBON	BEAVER MEADOWS BORO	HAZLETON AREA S D	1	0.5	1	0	0	52	0	12000	0	0	0		LUZERNE TAX COLLECTION DISTRICT
400503	LUZERNE	BLACK CREEK TWP	HAZLETON AREA S D	1	0.5	1	0	0	52	0	12000	0	0	0		LUZERNE TAX COLLECTION DISTRICT
400504	LUZERNE	BUTLER TWP	HAZLETON AREA S D	1	0.5	1	0	0	52	0	12000	0	0	0		LUZERNE TAX COLLECTION DISTRICT
400505	LUZERNE	CONYNGHAM BORO	HAZLETON AREA S D	1	0.5	1	0	0	52	0	12000	0	0	0		LUZERNE TAX COLLECTION DISTRICT
400506	LUZERNE	FOSTER TWP	HAZLETON AREA S D	1	0.5	1	0	0	52	0	12000	0	0	0		LUZERNE TAX COLLECTION DISTRICT
400507	LUZERNE	FREELAND BORO	HAZLETON AREA S D	1	0.5	1	0	0	52	0	12000	0	0	0		LUZERNE TAX COLLECTION DISTRICT
400508	LUZERNE	HAZLE TWP	HAZLETON AREA S D	1	0.5	1	0	0	52	0	12000	0	0	0		LUZERNE TAX COLLECTION DISTRICT
400509	LUZERNE	HAZLETON CITY	HAZLETON AREA S D	1.5	1.125	1	0	0	52	0	12000	0	0	0		LUZERNE TAX COLLECTION DISTRICT
400510	LUZERNE	JEDDO BORO	HAZLETON AREA S D	0.5	0.5	1	0	0	0	0	0	0	0			LUZERNE TAX COLLECTION DISTRICT
400511	LUZERNE	SUGARLOAF TWP	HAZLETON AREA S D	1	0.5	1	0	0	52	0	12000	0	0	0		LUZERNE TAX COLLECTION DISTRICT
400512	LUZERNE	WEST HAZLETON BORO	HAZLETON AREA S D	1	0.5	1	0	0	52	0	12000	0	0	0		LUZERNE TAX COLLECTION DISTRICT
400513	SCHUYLKILL	EAST UNION TWP	HAZLETON AREA S D	0.5	0.5	1	0	0	52	0	12000	0	0	0		LUZERNE TAX COLLECTION DISTRICT
400514	SCHUYLKILL	KLINE TWP	HAZLETON AREA S D	0.5	0.5	1	0	0	52	0	12000	0	0	0		LUZERNE TAX COLLECTION DISTRICT
400515	SCHUYLKILL	MCADOO BORO	HAZLETON AREA S D	0	0.5	1	0	0	0	0	0	0	0			LUZERNE TAX COLLECTION DISTRICT
400516	SCHUYLKILL	NORTH UNION TWP	HAZLETON AREA S D	0.5	0.5	1	0	0	0	0	0	0	0			LUZERNE TAX COLLECTION DISTRICT
400601	LUZERNE	HARVEYS LAKE BORO	LAKE-LEHMAN S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400602	LUZERNE	JACKSON TWP	LAKE-LEHMAN S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400603	LUZERNE	LAKE TWP	LAKE-LEHMAN S D	1	0.5	0.5	0	0	0	10	0	0	0		0	LUZERNE TAX COLLECTION DISTRICT
400604	LUZERNE	LEHMAN TWP	LAKE-LEHMAN S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400605	LUZERNE	ROSS TWP	LAKE-LEHMAN S D	0.5	0.5	0.5	0	0	5	5	0	0	0	53	0	LUZERNE TAX COLLECTION DISTRICT
400606	WYOMING	NOXEN TWP	LAKE-LEHMAN S D	1	0.5	0.5	0	0	0	10	0	0	0		0	LUZERNE TAX COLLECTION DISTRICT
400701	LUZERNE	FAIRMOUNT TWP	NORTHWEST AREA S D	0.5	0.5	0.5	0	0	0	0	0	0	0			LUZERNE TAX COLLECTION DISTRICT
400702	LUZERNE	HUNLOCK TWP	NORTHWEST AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		LUZERNE TAX COLLECTION DISTRICT
400703	LUZERNE	HUNTINGTON TWP	NORTHWEST AREA S D	0	0.5	0.5	0	0	10	0	0	0	0	0		LUZERNE TAX COLLECTION DISTRICT
400704	LUZERNE	NEW COLUMBUS BORO	NORTHWEST AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			LUZERNE TAX COLLECTION DISTRICT
400705	LUZERNE	SHICKSHINNY BORO	NORTHWEST AREA S D	0	0.5	0.5	0	0	35	0	12000	0	0	0		LUZERNE TAX COLLECTION DISTRICT
400706	LUZERNE	UNION TWP	NORTHWEST AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		LUZERNE TAX COLLECTION DISTRICT
400801	LUZERNE	AVOCA BORO	PITTSTON AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400802	LUZERNE	DUPONT BORO	PITTSTON AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400803	LUZERNE	DURYEA BORO	PITTSTON AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400804	LUZERNE	HUGHESTOWN BORO	PITTSTON AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400805	LUZERNE	JENKINS TWP	PITTSTON AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400806	LUZERNE	PITTSTON CITY	PITTSTON AREA S D	1	2.2	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400807	LUZERNE	PITTSTON TWP	PITTSTON AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400808	LUZERNE	YATESVILLE BORO	PITTSTON AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400901	LUZERNE	BEAR CREEK TWP	WILKES-BARRE AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400902	LUZERNE	BEAR CREEK VILLAGE BORO	WILKES-BARRE AREA S D	0	0.5	0.5	0	0	5	5	0	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400903	LUZERNE	BUCK TWP	WILKES-BARRE AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400904	LUZERNE	LAFLIN BORO	WILKES-BARRE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400905	LUZERNE	LAUREL RUN BORO	WILKES-BARRE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400906	LUZERNE	PLAINS TWP	WILKES-BARRE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400907	LUZERNE	WILKES BARRE CITY	WILKES-BARRE AREA S D	1	2.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
400908	LUZERNE	WILKES BARRE TWP	WILKES-BARRE AREA S D	1	1	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
401001	LUZERNE	EXETER BORO	WYOMING AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
401002	LUZERNE	EXETER TWP	WYOMING AREA S D	1	0.5	0.5	0	0	25	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
401003	LUZERNE	WEST PITTSTON BORO	WYOMING AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
401004	LUZERNE	WEST WYOMING BORO	WYOMING AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
401005	LUZERNE	WYOMING BORO	WYOMING AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
401006	WYOMING	EXETER TWP	WYOMING AREA S D	0	0.5	0.5	0	0	5	5	0	0	0	0	0	LUZERNE TAX COLLECTION DISTRICT
401101	LUZERNE	COURTDALE BORO	WYOMING VALLEY WEST S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	LUZERNE TAX COLLECTION DISTRICT
401102	LUZERNE	EDWARDSVILLE BORO	WYOMING VALLEY WEST S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	LUZERNE TAX COLLECTION DISTRICT
401103	LUZERNE	FORTY FORT BORO	WYOMING VALLEY WEST S D	1	0.5	0.5	0	0	47	5	12000	12000	0	112	113	LUZERNE TAX COLLECTION DISTRICT
401104	LUZERNE	KINGSTON BORO	WYOMING VALLEY WEST S D	1	1.675	0.5	0	0	47	5	12000	12000	0	0	0	LUZERNE TAX COLLECTION DISTRICT
401105	LUZERNE	LARKSVILLE BORO	WYOMING VALLEY WEST S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	LUZERNE TAX COLLECTION DISTRICT
401106	LUZERNE	LUZERNE BORO	WYOMING VALLEY WEST S D	1	0.5	0.5	0	0	47	5	12000	12000	0	179	179	LUZERNE TAX COLLECTION DISTRICT
401107	LUZERNE	PLYMOUTH BORO	WYOMING VALLEY WEST S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	LUZERNE TAX COLLECTION DISTRICT
401108	LUZERNE	PRINGLE BORO	WYOMING VALLEY WEST S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	LUZERNE TAX COLLECTION DISTRICT
401109	LUZERNE	SWOYERSVILLE BORO	WYOMING VALLEY WEST S D	1	0.5	0.5	0	0	5	5	0	12000	0	0	0	LUZERNE TAX COLLECTION DISTRICT
410101	LYCOMING	FRANKLIN TWP	EAST LYCOMING S D	0.5	0.5	1.2	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410102	LYCOMING	HUGHESVILLE BORO	EAST LYCOMING S D	0.5	0.5	1.2	0	0	30	0	12000	0	2	139		LYCOMING TAX COLLECTION DISTRICT
410103	LYCOMING	JORDAN TWP	EAST LYCOMING S D	0.5	0.5	1.2	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410104	LYCOMING	MILL CREEK TWP	EAST LYCOMING S D	0	0.5	1.2	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410105	LYCOMING	MORELAND TWP	EAST LYCOMING S D	0	0.5	1.2	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410106	LYCOMING	PENN TWP	EAST LYCOMING S D	0	0.5	1.2	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410107	LYCOMING	PICTURE ROCKS BORO	EAST LYCOMING S D	0	0.5	1.2	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410108	LYCOMING	SHREWSBURY TWP	EAST LYCOMING S D	0	0.5	1.2	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410109	LYCOMING	WOLF TWP	EAST LYCOMING S D	0.5	0.5	1.2	0	0	10	0	1000	0	2	336		LYCOMING TAX COLLECTION DISTRICT
410201	CLINTON	AVIS BORO	JERSEY SHORE AREA S D	0.5	0.5	1.1	0	0	52	0	12000	0	2	20		LYCOMING TAX COLLECTION DISTRICT
410202	CLINTON	CRAWFORD TWP	JERSEY SHORE AREA S D	0	0.5	1.1	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410203	CLINTON	PINE CREEK TWP	JERSEY SHORE AREA S D	0.5	0.5	1.1	0	0	40	0	12000	0	2	238		LYCOMING TAX COLLECTION DISTRICT
410204	LYCOMING	ANTHONY TWP	JERSEY SHORE AREA S D	0.5	0.5	1.1	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410205	LYCOMING	BASTRESS TWP	JERSEY SHORE AREA S D	0	0.5	1.1	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410206	LYCOMING	BROWN TWP	JERSEY SHORE AREA S D	0.5	0.5	1.1	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410207	LYCOMING	CUMMINGS TWP	JERSEY SHORE AREA S D	0	0.5	1.1	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410208	LYCOMING	JERSEY SHORE BORO	JERSEY SHORE AREA S D	0.5	0.5	1.1	0	0	52	0	12000	0	2	0		LYCOMING TAX COLLECTION DISTRICT
410209	LYCOMING	LIMESTONE TWP	JERSEY SHORE AREA S D	0	0.5	1.1	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410210	LYCOMING	MCHENRY TWP	JERSEY SHORE AREA S D	0	0.5	1.1	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410211	LYCOMING	MIFFLIN TWP	JERSEY SHORE AREA S D	0.5	0.5	1.1	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410212	LYCOMING	NIPPENOSE TWP	JERSEY SHORE AREA S D	0	0.5	1.1	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410213	LYCOMING	PIATT TWP	JERSEY SHORE AREA S D	0.5	0.5	1.1	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410214	LYCOMING	PORTER TWP	JERSEY SHORE AREA S D	0.5	0.5	1.1	0	0	25	0	12000	0	2	246		LYCOMING TAX COLLECTION DISTRICT
410215	LYCOMING	SALLADASBURG BORO	JERSEY SHORE AREA S D	0.5	0.5	1.1	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410216	LYCOMING	WATSON TWP	JERSEY SHORE AREA S D	0.5	0.5	1.1	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410301	LYCOMING	LOYALSOCK TWP	LOYALSOCK TOWNSHIP S D	0.5	0.5	1.15	0	0	47	5	12000	0	2	177	177	LYCOMING TAX COLLECTION DISTRICT
410401	LYCOMING	BRADY TWP	MONTGOMERY AREA S D	0	0.5	1.25	0	0	52	0	12000	0	2	2		LYCOMING TAX COLLECTION DISTRICT
410402	LYCOMING	CLINTON TWP	MONTGOMERY AREA S D	0.5	0.5	1.25	0	0	52	0	12000	0	2	58		LYCOMING TAX COLLECTION DISTRICT
410403	LYCOMING	MONTGOMERY BORO	MONTGOMERY AREA S D	0	0.5	1.25	0	0	10	0	0	0	2	196		LYCOMING TAX COLLECTION DISTRICT
410404	LYCOMING	WASHINGTON TWP	MONTGOMERY AREA S D	0	0.5	1.25	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410501	LYCOMING	CASCADE TWP	MONTOURSVILLE AREA S D	0	0.5	1.15	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410502	LYCOMING	ELDRED TWP	MONTOURSVILLE AREA S D	0.5	0.5	1.15	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410503	LYCOMING	FAIRFIELD TWP	MONTOURSVILLE AREA S D	0.5	0.5	1.15	0	0	5	0	0	0	2	103		LYCOMING TAX COLLECTION DISTRICT
410504	LYCOMING	GAMBLE TWP	MONTOURSVILLE AREA S D	0.5	0.5	1.15	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410505	LYCOMING	MONTOURSVILLE BORO	MONTOURSVILLE AREA S D	0.5	0.5	1.15	0	0	52	0	12000	0	2	2		LYCOMING TAX COLLECTION DISTRICT
410506	LYCOMING	PLUNKETTS CREEK TWP	MONTOURSVILLE AREA S D	0	0.5	1.15	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410507	LYCOMING	UPPER FAIRFIELD TWP	MONTOURSVILLE AREA S D	0	0.5	1.15	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410601	LYCOMING	MUNCY BORO	MUNCY S D	0.5	0.5	1.25	0	0	47	5	12000	0	2	2	2	LYCOMING TAX COLLECTION DISTRICT
410602	LYCOMING	MUNCY CREEK TWP	MUNCY S D	0.5	0.5	1.25	0	0	47	5	12000	0	2	2	204	LYCOMING TAX COLLECTION DISTRICT
410603	LYCOMING	MUNCY TWP	MUNCY S D	0.5	0.5	1.25	0	0	47	5	12000	0	2	205	205	LYCOMING TAX COLLECTION DISTRICT
410701	LYCOMING	ARMSTRONG TWP	SOUTH WILLIAMSPORT A S D	0	0.5	1.1	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410702	LYCOMING	DUBOISTOWN BORO	SOUTH WILLIAMSPORT A S D	0	0.5	1.1	0	0	52	0	12000	0	2	82		LYCOMING TAX COLLECTION DISTRICT
410703	LYCOMING	SOUTH WILLIAMSPORT BORO	SOUTH WILLIAMSPORT A S D	0	0.5	1.1	0	0	52	0	12000	0	2	280		LYCOMING TAX COLLECTION DISTRICT
410704	LYCOMING	SUSQUEHANNA TWP	SOUTH WILLIAMSPORT A S D	0	0.5	1.1	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410801	LYCOMING	HEPBURN TWP	WILLIAMSPORT AREA S D	0	0.5	1.5	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410802	LYCOMING	LEWIS TWP	WILLIAMSPORT AREA S D	0.5	0.5	1.5	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410803	LYCOMING	LYCOMING TWP	WILLIAMSPORT AREA S D	0.5	0.5	1.5	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
410804	LYCOMING	OLD LYCOMING TWP	WILLIAMSPORT AREA S D	0.5	0.5	1.5	0	0	52	0	12000	0	2	225		LYCOMING TAX COLLECTION DISTRICT
410805	LYCOMING	WILLIAMSPORT CITY	WILLIAMSPORT AREA S D	0.5	0.5	1.5	0	0	52	0	12000	0	2	2		LYCOMING TAX COLLECTION DISTRICT
410806	LYCOMING	WOODWARD TWP	WILLIAMSPORT AREA S D	0.5	0.5	1.5	0	0	0	0	0	0	2			LYCOMING TAX COLLECTION DISTRICT
420101	MCKEAN	BRADFORD CITY	BRADFORD AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MCKEAN TAX COLLECTION DISTRICT
420102	MCKEAN	BRADFORD TWP	BRADFORD AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MCKEAN TAX COLLECTION DISTRICT
420103	MCKEAN	CORYDON TWP	BRADFORD AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			MCKEAN TAX COLLECTION DISTRICT
420104	MCKEAN	FOSTER TWP	BRADFORD AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	114		MCKEAN TAX COLLECTION DISTRICT
420105	MCKEAN	LAFAYETTE TWP	BRADFORD AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	153		MCKEAN TAX COLLECTION DISTRICT
420106	MCKEAN	LEWIS RUN BORO	BRADFORD AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	159		MCKEAN TAX COLLECTION DISTRICT
420201	ELK	HIGHLAND TWP	KANE AREA S D	1	0.5	0.7	0	0	0	0	0	0	0			MCKEAN TAX COLLECTION DISTRICT
420202	ELK	JONES TWP	KANE AREA S D	1	0.5	0.7	0	0	0	0	0	0	0			MCKEAN TAX COLLECTION DISTRICT
420203	MCKEAN	HAMILTON TWP	KANE AREA S D	1	0.5	0.7	0	0	0	0	0	0	0			MCKEAN TAX COLLECTION DISTRICT
420204	MCKEAN	KANE BORO	KANE AREA S D	1	0.5	0.7	0	0	52	0	12000	0	0	0		MCKEAN TAX COLLECTION DISTRICT
420205	MCKEAN	MT JEWETT BORO	KANE AREA S D	1	0.5	0.7	0	0	0	0	0	0	0			MCKEAN TAX COLLECTION DISTRICT
420206	MCKEAN	WETMORE TWP	KANE AREA S D	1	0.5	0.7	0	0	10	0	0	0	0	0		MCKEAN TAX COLLECTION DISTRICT
420301	MCKEAN	CERES TWP	OTTO-ELDRED S D	1	0.5	0.5	0	0	0	0	0	0	0			MCKEAN TAX COLLECTION DISTRICT
420302	MCKEAN	ELDRED BORO	OTTO-ELDRED S D	1	0.5	0.5	0	0	0	0	0	0	0			MCKEAN TAX COLLECTION DISTRICT
420303	MCKEAN	ELDRED TWP	OTTO-ELDRED S D	1	0.5	0.5	0	0	0	0	0	0	0			MCKEAN TAX COLLECTION DISTRICT
420304	MCKEAN	OTTO TWP	OTTO-ELDRED S D	1	0.5	0.5	0	0	0	0	0	0	0			MCKEAN TAX COLLECTION DISTRICT
420401	MCKEAN	ANNIN TWP	PORT ALLEGANY S D	0	0.5	0.5	10000	0	0	0	0	0	0			MCKEAN TAX COLLECTION DISTRICT
420402	MCKEAN	LIBERTY TWP	PORT ALLEGANY S D	1	0.5	0.5	0	0	0	0	0	0	0			MCKEAN TAX COLLECTION DISTRICT
420403	MCKEAN	PORT ALLEGANY BORO	PORT ALLEGANY S D	0	0.5	0.5	0	0	52	0	12000	0	0	0		MCKEAN TAX COLLECTION DISTRICT
420404	POTTER	PLEASANT VALLEY TWP	PORT ALLEGANY S D	0	0.5	0.5	0	0	0	0	0	0	0			MCKEAN TAX COLLECTION DISTRICT
420405	POTTER	ROULETTE TWP	PORT ALLEGANY S D	1	0.5	0.5	0	0	0	0	0	0	0			MCKEAN TAX COLLECTION DISTRICT
420501	MCKEAN	HAMLIN TWP	SMETHPORT AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MCKEAN TAX COLLECTION DISTRICT
420502	MCKEAN	KEATING TWP	SMETHPORT AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	151		MCKEAN TAX COLLECTION DISTRICT
420503	MCKEAN	NORWICH TWP	SMETHPORT AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			MCKEAN TAX COLLECTION DISTRICT
420504	MCKEAN	SERGEANT TWP	SMETHPORT AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			MCKEAN TAX COLLECTION DISTRICT
420505	MCKEAN	SMETHPORT BORO	SMETHPORT AREA S D	0	0.5	0.5	0	0	52	0	12000	0	0	272		MCKEAN TAX COLLECTION DISTRICT
430101	MERCER	DEER CREEK TWP	COMMODORE PERRY S D	1	0.5	0.5	0	0	0	10	0	0	0		0	MERCER TAX COLLECTION DISTRICT
430102	MERCER	OTTER CREEK TWP	COMMODORE PERRY S D	1	0.5	0.5	0	0	0	10	0	0	0		0	MERCER TAX COLLECTION DISTRICT
430103	MERCER	PERRY TWP	COMMODORE PERRY S D	1	0.5	0.5	0	0	0	10	0	0	0		0	MERCER TAX COLLECTION DISTRICT
430104	MERCER	SALEM TWP	COMMODORE PERRY S D	1	0.5	0.5	0	0	0	10	0	0	0		0	MERCER TAX COLLECTION DISTRICT
430105	MERCER	SANDY CREEK TWP	COMMODORE PERRY S D	1	0.5	0.5	0	0	0	10	0	0	0		0	MERCER TAX COLLECTION DISTRICT
430106	MERCER	SHEAKLEYVILLE BORO	COMMODORE PERRY S D	1	0.5	0.5	0	0	0	10	0	0	0		0	MERCER TAX COLLECTION DISTRICT
430201	MERCER	FARRELL CITY	FARRELL AREA S D	1	2	0.5	0	0	47	5	12000	0	0	0	0	MERCER TAX COLLECTION DISTRICT
430203	MERCER	HERMITAGE CITY	FARRELL AREA S D	1	1.75	0.5	0	0	47	5	12000	0	0	0	0	MERCER TAX COLLECTION DISTRICT
430301	MERCER	GREENVILLE BORO	GREENVILLE AREA S D	1	1.75	0.5	0	0	52	0	12000	0	0	0		MERCER TAX COLLECTION DISTRICT
430302	MERCER	HEMPFIELD TWP	GREENVILLE AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MERCER TAX COLLECTION DISTRICT
430303	MERCER	SUGAR GROVE TWP	GREENVILLE AREA S D	1	0.5	0.5	0	0	10	0	0	0	0	0		MERCER TAX COLLECTION DISTRICT
430401	MERCER	GROVE CITY BORO	GROVE CITY AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	135	136	MERCER TAX COLLECTION DISTRICT
430402	MERCER	LIBERTY TWP	GROVE CITY AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	MERCER TAX COLLECTION DISTRICT
430403	MERCER	PINE TWP	GROVE CITY AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	MERCER TAX COLLECTION DISTRICT
430404	MERCER	SPRINGFIELD TWP	GROVE CITY AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	MERCER TAX COLLECTION DISTRICT
430405	MERCER	WOLF CREEK TWP	GROVE CITY AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	MERCER TAX COLLECTION DISTRICT
430501	MERCER	HERMITAGE CITY	HERMITAGE S D	1	1.75	0.5	0	0	47	5	12000	0	0	0	0	MERCER TAX COLLECTION DISTRICT
430601	MERCER	FAIRVIEW TWP	LAKEVIEW S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	MERCER TAX COLLECTION DISTRICT
430602	MERCER	JACKSON CENTER BORO	LAKEVIEW S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	MERCER TAX COLLECTION DISTRICT
430603	MERCER	JACKSON TWP	LAKEVIEW S D	1	0.5	0.5	0	0	20	5	12000	0	0	142	143	MERCER TAX COLLECTION DISTRICT
430604	MERCER	LAKE TWP	LAKEVIEW S D	1	0.5	0.5	0	0	0	10	0	0	0		0	MERCER TAX COLLECTION DISTRICT
430605	MERCER	MILL CREEK TWP	LAKEVIEW S D	1	0.5	0.5	0	0	5	5	0	0	0	192	0	MERCER TAX COLLECTION DISTRICT
430606	MERCER	NEW LEBANON BORO	LAKEVIEW S D	0	0.5	0.5	0	0	0	10	0	0	0		0	MERCER TAX COLLECTION DISTRICT
430607	MERCER	NEW VERNON TWP	LAKEVIEW S D	0.5	0.5	0.5	0	0	45	5	12000	0	0	0	0	MERCER TAX COLLECTION DISTRICT
430608	MERCER	SANDY LAKE BORO	LAKEVIEW S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	MERCER TAX COLLECTION DISTRICT
430609	MERCER	SANDY LAKE TWP	LAKEVIEW S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	MERCER TAX COLLECTION DISTRICT
430610	MERCER	STONEBORO BORO	LAKEVIEW S D	1	0.5	0.5	0	0	0	10	0	0	0		0	MERCER TAX COLLECTION DISTRICT
430611	MERCER	WORTH TWP	LAKEVIEW S D	1	0.5	0.5	0	0	0	5	0	0	0		0	MERCER TAX COLLECTION DISTRICT
430701	MERCER	COOLSPRING TWP	MERCER AREA S D	1	0.5	0.5	0	0	5	5	1000	0	0	12	0	MERCER TAX COLLECTION DISTRICT
430702	MERCER	EAST LACKAWANNOCK TWP	MERCER AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	MERCER TAX COLLECTION DISTRICT
430703	MERCER	FINDLEY TWP	MERCER AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	108	109	MERCER TAX COLLECTION DISTRICT
430704	MERCER	JEFFERSON TWP	MERCER AREA S D	0.5	0.5	0.5	0	0	5	5	0	0	0	0	0	MERCER TAX COLLECTION DISTRICT
430705	MERCER	MERCER BORO	MERCER AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	189	190	MERCER TAX COLLECTION DISTRICT
430801	MERCER	DELAWARE TWP	REYNOLDS S D	1	0.5	0.5	0	0	0	10	0	0	0		0	MERCER TAX COLLECTION DISTRICT
430802	MERCER	FREDONIA BORO	REYNOLDS S D	1	0.5	0.5	0	0	0	10	0	0	0		0	MERCER TAX COLLECTION DISTRICT
430803	MERCER	PYMATUNING TWP	REYNOLDS S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	MERCER TAX COLLECTION DISTRICT
430804	MERCER	WEST SALEM TWP	REYNOLDS S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	MERCER TAX COLLECTION DISTRICT
430901	MERCER	SHARON CITY	SHARON CITY S D	1	1.75	0.5	0	0	47	5	12000	0	0	0	0	MERCER TAX COLLECTION DISTRICT
431001	MERCER	CLARK BORO	SHARPSVILLE AREA S D	1	0.5	0.5	0	0	40	0	12000	0	0	0		MERCER TAX COLLECTION DISTRICT
431002	MERCER	SHARPSVILLE BORO	SHARPSVILLE AREA S D	1	0.5	0.5	0	0	10	0	0	0	0	0		MERCER TAX COLLECTION DISTRICT
431003	MERCER	SOUTH PYMATUNING TWP	SHARPSVILLE AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MERCER TAX COLLECTION DISTRICT
431101	MERCER	LACKAWANNOCK TWP	WEST MIDDLESEX AREA S D	1	0.5	0.5	0	0	0	10	0	0	0		0	MERCER TAX COLLECTION DISTRICT
431102	MERCER	SHENANGO TWP	WEST MIDDLESEX AREA S D	1	0.5	0.5	0	0	42	10	12000	0	0	0	0	MERCER TAX COLLECTION DISTRICT
431103	MERCER	WEST MIDDLESEX BORO	WEST MIDDLESEX AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	MERCER TAX COLLECTION DISTRICT
440101	MIFFLIN	ARMAGH TWP	MIFFLIN COUNTY S D	1	0.5	0.85	0	0	47	5	12000	0	2	2	2	MIFFLIN TAX COLLECTION DISTRICT
440102	MIFFLIN	BRATTON TWP	MIFFLIN COUNTY S D	1	0.5	0.85	0	0	0	10	0	0	2		2	MIFFLIN TAX COLLECTION DISTRICT
440103	MIFFLIN	BROWN TWP	MIFFLIN COUNTY S D	1	0.5	0.85	0	0	47	5	12000	0	2	2	2	MIFFLIN TAX COLLECTION DISTRICT
440104	MIFFLIN	BURNHAM BORO	MIFFLIN COUNTY S D	1	0.5	0.85	0	0	47	5	12000	0	2	2	2	MIFFLIN TAX COLLECTION DISTRICT
440105	MIFFLIN	DECATUR TWP	MIFFLIN COUNTY S D	1	0.5	0.85	0	0	5	5	12000	0	2	2	2	MIFFLIN TAX COLLECTION DISTRICT
440106	MIFFLIN	DERRY TWP	MIFFLIN COUNTY S D	1	0.5	0.85	0	0	47	5	12000	0	2	2	2	MIFFLIN TAX COLLECTION DISTRICT
440107	MIFFLIN	GRANVILLE TWP	MIFFLIN COUNTY S D	1	0.5	0.85	0	0	47	5	12000	0	2	2	2	MIFFLIN TAX COLLECTION DISTRICT
440108	MIFFLIN	JUNIATA TERRACE BORO	MIFFLIN COUNTY S D	0.5	0.5	0.85	0	0	5	5	0	0	2	2	2	MIFFLIN TAX COLLECTION DISTRICT
440109	MIFFLIN	LEWISTOWN BORO	MIFFLIN COUNTY S D	1	0.5	0.85	0	0	47	5	12000	0	2	2	2	MIFFLIN TAX COLLECTION DISTRICT
440110	MIFFLIN	MCVEYTOWN BORO	MIFFLIN COUNTY S D	1	0.5	0.85	0	0	0	10	0	0	2		2	MIFFLIN TAX COLLECTION DISTRICT
440111	MIFFLIN	MENNO TWP	MIFFLIN COUNTY S D	1	0.5	0.85	0	0	5	5	0	0	2	2	2	MIFFLIN TAX COLLECTION DISTRICT
440112	MIFFLIN	OLIVER TWP	MIFFLIN COUNTY S D	1	0.5	0.85	0	0	5	5	0	0	2	2	2	MIFFLIN TAX COLLECTION DISTRICT
440113	MIFFLIN	UNION TWP	MIFFLIN COUNTY S D	1	0.5	0.85	0	0	47	5	12000	0	2	2	2	MIFFLIN TAX COLLECTION DISTRICT
450101	MONROE	EAST STROUDSBURG BORO	EAST STROUSBG AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	MONROE TAX COLLECTION DISTRICT
450102	MONROE	MIDDLE SMITHFIELD TWP	EAST STROUSBG AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	MONROE TAX COLLECTION DISTRICT
450103	MONROE	PRICE TWP	EAST STROUSBG AREA S D	1	0.5	0.5	0	0	0	10	0	0	0		0	MONROE TAX COLLECTION DISTRICT
450104	MONROE	SMITHFIELD TWP	EAST STROUSBG AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	MONROE TAX COLLECTION DISTRICT
450105	PIKE	LEHMAN TWP	EAST STROUSBG AREA S D	0.5	0.5	0.5	0	0	5	5	0	0	0	0	0	MONROE TAX COLLECTION DISTRICT
450106	PIKE	PORTER TWP	EAST STROUSBG AREA S D	1	0.5	0.5	0	0	0	10	0	0	0		0	MONROE TAX COLLECTION DISTRICT
450201	MONROE	CHESTNUTHILL TWP	PLEASANT VALLEY S D	1	0.5	0.5	0	0	0	0	0	0	0			MONROE TAX COLLECTION DISTRICT
450202	MONROE	ELDRED TWP	PLEASANT VALLEY S D	1	0.5	0.5	0	0	0	0	0	0	0			MONROE TAX COLLECTION DISTRICT
450203	MONROE	POLK TWP	PLEASANT VALLEY S D	1	0.5	0.5	0	0	0	0	0	0	0			MONROE TAX COLLECTION DISTRICT
450204	MONROE	ROSS TWP	PLEASANT VALLEY S D	1	0.5	0.5	0	0	0	0	0	0	0			MONROE TAX COLLECTION DISTRICT
450301	MONROE	BARRETT TWP	POCONO MOUNTAIN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONROE TAX COLLECTION DISTRICT
450302	MONROE	COOLBAUGH TWP	POCONO MOUNTAIN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONROE TAX COLLECTION DISTRICT
450303	MONROE	JACKSON TWP	POCONO MOUNTAIN S D	1	0.75	0.5	0	0	0	0	0	0	0			MONROE TAX COLLECTION DISTRICT
450304	MONROE	MOUNT POCONO BORO	POCONO MOUNTAIN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONROE TAX COLLECTION DISTRICT
450305	MONROE	PARADISE TWP	POCONO MOUNTAIN S D	1	0.75	0.5	0	0	30	0	12000	0	0	0		MONROE TAX COLLECTION DISTRICT
450306	MONROE	POCONO TWP	POCONO MOUNTAIN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONROE TAX COLLECTION DISTRICT
450307	MONROE	TOBYHANNA TWP	POCONO MOUNTAIN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONROE TAX COLLECTION DISTRICT
450308	MONROE	TUNKHANNOCK TWP	POCONO MOUNTAIN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONROE TAX COLLECTION DISTRICT
450401	MONROE	DELAWARE WATER GAP BORO	STROUDSBURG AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	MONROE TAX COLLECTION DISTRICT
450402	MONROE	HAMILTON TWP	STROUDSBURG AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	MONROE TAX COLLECTION DISTRICT
450403	MONROE	STROUD TWP	STROUDSBURG AREA S D	1	0.75	0.5	0	0	47	5	12000	0	0	0	0	MONROE TAX COLLECTION DISTRICT
450404	MONROE	STROUDSBURG BORO	STROUDSBURG AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	MONROE TAX COLLECTION DISTRICT
460101	MONTGOMERY	ABINGTON TWP	ABINGTON S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
460102	MONTGOMERY	ROCKLEDGE BORO	ABINGTON S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
460201	MONTGOMERY	BRYN ATHYN BORO	BRYN ATHYN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
460301	MONTGOMERY	CHELTENHAM TWP	CHELTENHAM TWP S D	1	1	0.5	2000	0	47	5	12000	0	0	0	0	MONTGOMERY TAX COLLECTION DISTRICT
460401	MONTGOMERY	CONSHOHOCKEN BORO	COLONIAL S D	1	0.5	0.5	0	0	52	0	12000	0	0	64		MONTGOMERY TAX COLLECTION DISTRICT
460402	MONTGOMERY	PLYMOUTH TWP	COLONIAL S D	1	0.8	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
460403	MONTGOMERY	WHITEMARSH TWP	COLONIAL S D	1	0.75	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
460501	MONTGOMERY	HATBORO BORO	HATBORO-HORSHAM S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
460502	MONTGOMERY	HORSHAM TWP	HATBORO-HORSHAM S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
460601	MONTGOMERY	JENKINTOWN BORO	JENKINTOWN S D	1	0	1	0	0	42	10	12000	0	0	0	0	MONTGOMERY TAX COLLECTION DISTRICT
460701	MONTGOMERY	LOWER MERION TWP	LOWER MERION S D	0	0	0	0	0	47	5	12000	0	0	170	171	MONTGOMERY TAX COLLECTION DISTRICT
460702	MONTGOMERY	NARBERTH BORO	LOWER MERION S D	1	1	0	12000	0	0	5	0	0	0		0	MONTGOMERY TAX COLLECTION DISTRICT
460801	MONTGOMERY	LOWER MORELAND TWP	LOWER MORELAND TWP S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
460901	MONTGOMERY	LOWER PROVIDENCE TWP	METHACTON S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	MONTGOMERY TAX COLLECTION DISTRICT
460902	MONTGOMERY	WORCESTER TWP	METHACTON S D	1	0.5	0.5	0	0	0	10	0	0	0		0	MONTGOMERY TAX COLLECTION DISTRICT
461001	MONTGOMERY	EAST NORRITON TWP	NORRISTOWN AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
461002	MONTGOMERY	NORRISTOWN BORO	NORRISTOWN AREA S D	1	1.6	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
461003	MONTGOMERY	WEST NORRITON TWP	NORRISTOWN AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
461101	BUCKS	NEW BRITAIN TWP	NORTH PENN S D	1	0.625	0.5	0	0	52	0	12000	0	0	2		MONTGOMERY TAX COLLECTION DISTRICT
461102	MONTGOMERY	HATFIELD BORO	NORTH PENN S D	0.5	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
461103	MONTGOMERY	HATFIELD TWP	NORTH PENN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
461104	MONTGOMERY	LANSDALE BORO	NORTH PENN S D	1	0.5	0.5	5000	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
461105	MONTGOMERY	MONTGOMERY TWP	NORTH PENN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
461106	MONTGOMERY	NORTH WALES BORO	NORTH PENN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
461107	MONTGOMERY	TOWAMENCIN TWP	NORTH PENN S D	1	0.5	0.5	5000	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
461108	MONTGOMERY	UPPER GWYNEDD TWP	NORTH PENN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
461109	BUCKS	HILLTOWN TWP	NORTH PENN S D	1	0.5	0.5	0	0	52	0	12000	0	0	2		MONTGOMERY TAX COLLECTION DISTRICT
461201	MONTGOMERY	COLLEGEVILLE BORO	PERKIOMEN VALLEY S D	1	0.5	0.9	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
461202	MONTGOMERY	LOWER FREDERICK TWP	PERKIOMEN VALLEY S D	1	0.55	0.9	0	0	0	0	0	0	0			MONTGOMERY TAX COLLECTION DISTRICT
461203	MONTGOMERY	PERKIOMEN TWP	PERKIOMEN VALLEY S D	1	0.625	0.9	0	0	0	0	0	0	0			MONTGOMERY TAX COLLECTION DISTRICT
461204	MONTGOMERY	SCHWENKSVILLE BORO	PERKIOMEN VALLEY S D	1	0.5	0.9	0	0	0	0	0	0	0			MONTGOMERY TAX COLLECTION DISTRICT
461205	MONTGOMERY	SKIPPACK TWP	PERKIOMEN VALLEY S D	1	0.75	0.9	0	0	0	0	0	0	0			MONTGOMERY TAX COLLECTION DISTRICT
461206	MONTGOMERY	TRAPPE BORO	PERKIOMEN VALLEY S D	1	0.5	0.9	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
461301	MONTGOMERY	LOWER POTTSGROVE TWP	POTTSGROVE S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	MONTGOMERY TAX COLLECTION DISTRICT
461302	MONTGOMERY	UPPER POTTSGROVE TWP	POTTSGROVE S D	1	0.75	0.5	0	0	47	5	12000	12000	0	0	0	MONTGOMERY TAX COLLECTION DISTRICT
461303	MONTGOMERY	WEST POTTSGROVE TWP	POTTSGROVE S D	1	0.5	0.5	0	0	45	5	12000	12000	0	0	0	MONTGOMERY TAX COLLECTION DISTRICT
461401	MONTGOMERY	POTTSTOWN BORO	POTTSTOWN S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	MONTGOMERY TAX COLLECTION DISTRICT
461501	MONTGOMERY	FRANCONIA TWP	SOUDERTON AREA S D	1	0.75	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
461502	MONTGOMERY	LOWER SALFORD TWP	SOUDERTON AREA S D	1	0.75	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
461503	MONTGOMERY	SALFORD TWP	SOUDERTON AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			MONTGOMERY TAX COLLECTION DISTRICT
461504	MONTGOMERY	SOUDERTON BORO	SOUDERTON AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
461505	BUCKS / MONTGOMERY	TELFORD BORO	SOUDERTON AREA S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
461506	MONTGOMERY	UPPER SALFORD TWP	SOUDERTON AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			MONTGOMERY TAX COLLECTION DISTRICT
461601	MONTGOMERY	SPRINGFIELD TWP	SPRINGFIELD TWP S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
461701	CHESTER	SPRING CITY BORO	SPRING-FORD AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	MONTGOMERY TAX COLLECTION DISTRICT
461702	MONTGOMERY	LIMERICK TWP	SPRING-FORD AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	MONTGOMERY TAX COLLECTION DISTRICT
461703	MONTGOMERY	ROYERSFORD BORO	SPRING-FORD AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	MONTGOMERY TAX COLLECTION DISTRICT
461704	MONTGOMERY	UPPER PROVIDENCE TWP	SPRING-FORD AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	MONTGOMERY TAX COLLECTION DISTRICT
461801	MONTGOMERY	UPPER DUBLIN TWP	UPPER DUBLIN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
461901	MONTGOMERY	BRIDGEPORT BORO	UPPER MERION AREA S D	1	1	0	0	0	47	5	12000	0	0	0	0	MONTGOMERY TAX COLLECTION DISTRICT
461902	MONTGOMERY	UPPER MERION TWP	UPPER MERION AREA S D	0	0	0	0	0	47	5	12000	0	0	306	307	MONTGOMERY TAX COLLECTION DISTRICT
461903	MONTGOMERY	WEST CONSHOHOCKEN BORO	UPPER MERION AREA S D	1	1	0	0	0	52	0	12000	0	0	324		MONTGOMERY TAX COLLECTION DISTRICT
462001	MONTGOMERY	UPPER MORELAND TWP	UPPER MORELAND TWP S D	1	0.5	0.5	4000	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
462101	BERKS	HEREFORD TWP	UPPER PERKIOMEN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
462102	MONTGOMERY	EAST GREENVILLE BORO	UPPER PERKIOMEN S D	1	0.5	0.5	0	0	52	0	12000	0	0	86		MONTGOMERY TAX COLLECTION DISTRICT
462103	MONTGOMERY	GREEN LANE BORO	UPPER PERKIOMEN S D	1	0.5	0.5	0	0	0	0	0	0	0			MONTGOMERY TAX COLLECTION DISTRICT
462104	MONTGOMERY	MARLBOROUGH TWP	UPPER PERKIOMEN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
462105	MONTGOMERY	PENNSBURG BORO	UPPER PERKIOMEN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
462106	MONTGOMERY	RED HILL BORO	UPPER PERKIOMEN S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
462107	MONTGOMERY	UPPER HANOVER TWP	UPPER PERKIOMEN S D	1	0.5	0.5	0	0	10	0	2000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
462201	MONTGOMERY	AMBLER BORO	WISSAHICKON S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
462202	MONTGOMERY	LOWER GWYNEDD TWP	WISSAHICKON S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
462203	MONTGOMERY	WHITPAIN TWP	WISSAHICKON S D	1	0.56	0.5	0	0	52	0	12000	0	0	0		MONTGOMERY TAX COLLECTION DISTRICT
470101	MONTOUR	COOPER TWP	DANVILLE AREA S D	1	0.5	1.15	0	0	52	0	12000	0	66	67		MONTOUR TAX COLLECTION DISTRICT
470102	MONTOUR	DANVILLE BORO	DANVILLE AREA S D	1	0.5	1.15	0	0	52	0	12000	0	66	76		MONTOUR TAX COLLECTION DISTRICT
470103	MONTOUR	DERRY TWP	DANVILLE AREA S D	1	0.5	1.15	0	0	30	0	12000	0	66	80		MONTOUR TAX COLLECTION DISTRICT
470104	MONTOUR	LIBERTY TWP	DANVILLE AREA S D	0	0.5	1.15	0	0	0	0	0	0	66			MONTOUR TAX COLLECTION DISTRICT
470105	MONTOUR	MAHONING TWP	DANVILLE AREA S D	1	0.5	1.15	0	0	52	0	12000	0	66	67		MONTOUR TAX COLLECTION DISTRICT
470106	MONTOUR	MAYBERRY TWP	DANVILLE AREA S D	0	0.5	1.15	0	0	0	0	0	0	66			MONTOUR TAX COLLECTION DISTRICT
470107	MONTOUR	VALLEY TWP	DANVILLE AREA S D	0	0.5	1.15	0	0	10	0	0	0	66	309		MONTOUR TAX COLLECTION DISTRICT
470108	MONTOUR	WASHINGTONVILLE BORO	DANVILLE AREA S D	0	0.5	1.15	0	0	0	0	0	0	66			MONTOUR TAX COLLECTION DISTRICT
470109	MONTOUR	WEST HEMLOCK TWP	DANVILLE AREA S D	1	0.5	1.15	0	0	0	0	0	0	66			MONTOUR TAX COLLECTION DISTRICT
470110	NORTHUMBERLAND	RIVERSIDE BORO	DANVILLE AREA S D	1	0.5	1.15	0	0	52	0	12000	0	66	252		MONTOUR TAX COLLECTION DISTRICT
470111	NORTHUMBERLAND	RUSH TWP	DANVILLE AREA S D	0	0.5	1.15	0	0	0	0	0	0	66			MONTOUR TAX COLLECTION DISTRICT
480101	NORTHAMPTON	BANGOR BORO	BANGOR AREA S D	1	0.53	0.7	0	0	47	5	12000	12000	2	0	0	NORTHAMPTON TAX COLLECTION DISTRICT
480102	NORTHAMPTON	EAST BANGOR BORO	BANGOR AREA S D	1	0.5	0.7	0	0	5	5	0	12000	2	2	0	NORTHAMPTON TAX COLLECTION DISTRICT
480103	NORTHAMPTON	LOWER MT BETHEL TWP	BANGOR AREA S D	1	0.75	0.7	0	0	47	5	12000	12000	2	2	2	NORTHAMPTON TAX COLLECTION DISTRICT
480104	NORTHAMPTON	PORTLAND BORO	BANGOR AREA S D	1	0.5	0.7	0	0	47	5	12000	12000	2	0	0	NORTHAMPTON TAX COLLECTION DISTRICT
480105	NORTHAMPTON	ROSETO BORO	BANGOR AREA S D	1	0.5	0.7	0	0	5	5	0	12000	2	2	2	NORTHAMPTON TAX COLLECTION DISTRICT
480106	NORTHAMPTON	UPPER MT BETHEL TWP	BANGOR AREA S D	1	0.625	0.7	0	0	47	5	12000	12000	2	0	0	NORTHAMPTON TAX COLLECTION DISTRICT
480107	NORTHAMPTON	WASHINGTON TWP	BANGOR AREA S D	1	0.5	0.7	0	0	47	5	12000	12000	2	0	0	NORTHAMPTON TAX COLLECTION DISTRICT
480201	LEHIGH	FOUNTAIN HILL BORO	BETHLEHEM AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	0	0	NORTHAMPTON TAX COLLECTION DISTRICT
480202	LEHIGH / NORTHAMPTON	BETHLEHEM CITY	BETHLEHEM AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	NORTHAMPTON TAX COLLECTION DISTRICT
480203	NORTHAMPTON	BETHLEHEM TWP	BETHLEHEM AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	0	0	NORTHAMPTON TAX COLLECTION DISTRICT
480204	NORTHAMPTON	FREEMANSBURG BORO	BETHLEHEM AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	0	0	NORTHAMPTON TAX COLLECTION DISTRICT
480205	NORTHAMPTON	HANOVER TWP	BETHLEHEM AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	0	0	NORTHAMPTON TAX COLLECTION DISTRICT
480302	NORTHAMPTON	EASTON CITY	EASTON AREA S D	1	1.45	0.5	0	0	52	0	12000	0	2	2		NORTHAMPTON TAX COLLECTION DISTRICT
480303	NORTHAMPTON	FORKS TWP	EASTON AREA S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		NORTHAMPTON TAX COLLECTION DISTRICT
480304	NORTHAMPTON	LOWER MT BETHEL TWP	EASTON AREA S D	1	0.75	0.5	0	0	52	0	12000	0	2	2		NORTHAMPTON TAX COLLECTION DISTRICT
480305	NORTHAMPTON	PALMER TWP	EASTON AREA S D	1	0.5	0.5	0	0	52	0	12000	0	2	0		NORTHAMPTON TAX COLLECTION DISTRICT
480401	NORTHAMPTON	BUSHKILL TWP	NAZARETH AREA S D	1	0.75	0.7	0	0	52	0	12000	0	2	44		NORTHAMPTON TAX COLLECTION DISTRICT
480402	NORTHAMPTON	LOWER NAZARETH TWP	NAZARETH AREA S D	1	0.75	0.7	0	0	52	0	12000	0	2	172		NORTHAMPTON TAX COLLECTION DISTRICT
480403	NORTHAMPTON	NAZARETH BORO	NAZARETH AREA S D	1	0.5	0.7	0	0	52	0	12000	0	2	2		NORTHAMPTON TAX COLLECTION DISTRICT
480404	NORTHAMPTON	STOCKERTOWN BORO	NAZARETH AREA S D	1	0.5	0.7	0	0	52	0	12000	0	2	2		NORTHAMPTON TAX COLLECTION DISTRICT
480405	NORTHAMPTON	TATAMY BORO	NAZARETH AREA S D	1	0.5	0.7	0	0	52	0	12000	0	2	2		NORTHAMPTON TAX COLLECTION DISTRICT
480406	NORTHAMPTON	UPPER NAZARETH TWP	NAZARETH AREA S D	1	0.75	0.7	0	0	52	0	12000	0	2	2		NORTHAMPTON TAX COLLECTION DISTRICT
480407	NORTHAMPTON	PALMER TWP	NAZARETH AREA S D	1	0.5	0.7	0	0	52	0	12000	0	2	0		NORTHAMPTON TAX COLLECTION DISTRICT
480501	NORTHAMPTON	ALLEN TWP	NORTHAMPTON AREA S D	1	0.5	0.7	0	0	52	0	12000	0	2	2		NORTHAMPTON TAX COLLECTION DISTRICT
480502	NORTHAMPTON	BATH BORO	NORTHAMPTON AREA S D	1	0.5	0.7	0	0	52	0	12000	0	2	2		NORTHAMPTON TAX COLLECTION DISTRICT
480503	NORTHAMPTON	CHAPMAN BORO	NORTHAMPTON AREA S D	1	0.5	0.7	0	0	0	0	0	0	2			NORTHAMPTON TAX COLLECTION DISTRICT
480504	NORTHAMPTON	EAST ALLEN TWP	NORTHAMPTON AREA S D	1	0.75	0.7	0	0	52	0	12000	0	2	2		NORTHAMPTON TAX COLLECTION DISTRICT
480505	NORTHAMPTON	LEHIGH TWP	NORTHAMPTON AREA S D	1	0.5	0.7	0	0	52	0	12000	0	2	2		NORTHAMPTON TAX COLLECTION DISTRICT
480506	NORTHAMPTON	MOORE TWP	NORTHAMPTON AREA S D	1	0.75	0.7	0	0	52	0	12000	0	2	2		NORTHAMPTON TAX COLLECTION DISTRICT
480507	NORTHAMPTON	NORTHAMPTON BORO	NORTHAMPTON AREA S D	1	0.5	0.7	0	0	52	0	12000	0	2	220		NORTHAMPTON TAX COLLECTION DISTRICT
480601	NORTHAMPTON	PEN ARGYL BORO	PEN ARGYL AREA S D	1	0.5	0.85	0	0	52	0	12000	0	2	0		NORTHAMPTON TAX COLLECTION DISTRICT
480602	NORTHAMPTON	PLAINFIELD TWP	PEN ARGYL AREA S D	1	0.75	0.85	0	0	52	0	12000	0	2	2		NORTHAMPTON TAX COLLECTION DISTRICT
480603	NORTHAMPTON	WIND GAP BORO	PEN ARGYL AREA S D	1	0.5	0.85	0	0	52	0	12000	0	2	2		NORTHAMPTON TAX COLLECTION DISTRICT
480701	NORTHAMPTON	HELLERTOWN BORO	SAUCON VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	NORTHAMPTON TAX COLLECTION DISTRICT
480702	NORTHAMPTON	LOWER SAUCON TWP	SAUCON VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	NORTHAMPTON TAX COLLECTION DISTRICT
480703	NORTHAMPTON	BETHLEHEM CITY	SAUCON VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	NORTHAMPTON TAX COLLECTION DISTRICT
480801	NORTHAMPTON	GLENDON BORO	WILSON AREA S D	1	0.5	0.5	0	0	5	5	2000	0	2	125	126	NORTHAMPTON TAX COLLECTION DISTRICT
480802	NORTHAMPTON	WEST EASTON BORO	WILSON AREA S D	1	0.5	0.5	0	0	0	5	0	0	2		325	NORTHAMPTON TAX COLLECTION DISTRICT
480803	NORTHAMPTON	WILLIAMS TWP	WILSON AREA S D	1	0.75	0.5	0	0	47	5	12000	0	2	2	2	NORTHAMPTON TAX COLLECTION DISTRICT
480804	NORTHAMPTON	WILSON BORO	WILSON AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	335	335	NORTHAMPTON TAX COLLECTION DISTRICT
490101	NORTHUMBERLAND	HERNDON BORO	LINE MOUNTAIN S D	1	0.5	0.5	0	0	10	0	0	0	2	2		NORTHUMBERLAND TAX COLLECTION DISTRICT
490102	NORTHUMBERLAND	JACKSON TWP	LINE MOUNTAIN S D	1	0.5	0.5	0	0	10	0	0	0	2	144		NORTHUMBERLAND TAX COLLECTION DISTRICT
490103	NORTHUMBERLAND	JORDAN TWP	LINE MOUNTAIN S D	0	0.5	0.5	0	0	0	0	0	0	2			NORTHUMBERLAND TAX COLLECTION DISTRICT
490104	NORTHUMBERLAND	LITTLE MAHANOY TWP	LINE MOUNTAIN S D	1	0.5	0.5	0	0	0	0	0	0	2			NORTHUMBERLAND TAX COLLECTION DISTRICT
490105	NORTHUMBERLAND	LOWER AUGUSTA TWP	LINE MOUNTAIN S D	0	0.5	0.5	0	0	0	0	0	0	2			NORTHUMBERLAND TAX COLLECTION DISTRICT
490106	NORTHUMBERLAND	LOWER MAHANOY TWP	LINE MOUNTAIN S D	1	0.5	0.5	0	0	0	0	0	0	2			NORTHUMBERLAND TAX COLLECTION DISTRICT
490107	NORTHUMBERLAND	UPPER MAHANOY TWP	LINE MOUNTAIN S D	1	0.5	0.5	0	0	0	0	0	0	2			NORTHUMBERLAND TAX COLLECTION DISTRICT
490108	NORTHUMBERLAND	WASHINGTON TWP	LINE MOUNTAIN S D	1	0.5	0.5	0	0	0	0	0	0	2			NORTHUMBERLAND TAX COLLECTION DISTRICT
490109	NORTHUMBERLAND	WEST CAMERON TWP	LINE MOUNTAIN S D	0	0.5	0.5	0	0	0	0	0	0	2			NORTHUMBERLAND TAX COLLECTION DISTRICT
490110	NORTHUMBERLAND	ZERBE TWP	LINE MOUNTAIN S D	1	0.5	0.5	0	0	0	0	0	0	2			NORTHUMBERLAND TAX COLLECTION DISTRICT
490201	NORTHUMBERLAND	EAST CHILLISQUAQUE TWP	MILTON AREA S D	1	0.5	1.3	0	0	0	0	0	0	2			NORTHUMBERLAND TAX COLLECTION DISTRICT
490202	NORTHUMBERLAND	MILTON BORO	MILTON AREA S D	0.5	0.5	1.3	0	0	52	0	12000	0	2	2		NORTHUMBERLAND TAX COLLECTION DISTRICT
490203	NORTHUMBERLAND	TURBOT TWP	MILTON AREA S D	1	0.5	1.3	0	0	52	0	12000	0	2	2		NORTHUMBERLAND TAX COLLECTION DISTRICT
490204	NORTHUMBERLAND	WEST CHILLISQUAQUE TWP	MILTON AREA S D	0	0.5	1.3	0	0	52	0	12000	0	2	2		NORTHUMBERLAND TAX COLLECTION DISTRICT
490205	UNION	WHITE DEER TWP	MILTON AREA S D	1	0.5	1.3	0	0	52	0	12000	0	2	2		NORTHUMBERLAND TAX COLLECTION DISTRICT
490301	COLUMBIA	CENTRALIA BORO	MOUNT CARMEL AREA S D	0.5	0.5	0.5	0	0	5	5	0	0	2	0	53	NORTHUMBERLAND TAX COLLECTION DISTRICT
490302	NORTHUMBERLAND	KULPMONT BORO	MOUNT CARMEL AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	53	NORTHUMBERLAND TAX COLLECTION DISTRICT
490303	NORTHUMBERLAND	MARION HEIGHTS BORO	MOUNT CARMEL AREA S D	1	0.5	0.5	0	0	5	5	0	0	2	2	53	NORTHUMBERLAND TAX COLLECTION DISTRICT
490304	NORTHUMBERLAND	MT CARMEL BORO	MOUNT CARMEL AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	2	2	53	NORTHUMBERLAND TAX COLLECTION DISTRICT
490305	NORTHUMBERLAND	MT CARMEL TWP	MOUNT CARMEL AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	0	53	NORTHUMBERLAND TAX COLLECTION DISTRICT
490401	NORTHUMBERLAND	COAL TWP	SHAMOKIN AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	NORTHUMBERLAND TAX COLLECTION DISTRICT
490402	NORTHUMBERLAND	EAST CAMERON TWP	SHAMOKIN AREA S D	1	0.5	0.5	0	0	0	10	0	0	2		0	NORTHUMBERLAND TAX COLLECTION DISTRICT
490403	NORTHUMBERLAND	SHAMOKIN CITY	SHAMOKIN AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	NORTHUMBERLAND TAX COLLECTION DISTRICT
490404	NORTHUMBERLAND	SHAMOKIN TWP	SHAMOKIN AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	0	NORTHUMBERLAND TAX COLLECTION DISTRICT
490501	NORTHUMBERLAND	NORTHUMBERLAND BORO	SHIKELLAMY S D	0	0.5	0.95	0	0	52	0	12000	0	2	222		NORTHUMBERLAND TAX COLLECTION DISTRICT
490502	NORTHUMBERLAND	POINT TWP	SHIKELLAMY S D	0	0.5	0.95	0	0	52	0	12000	0	2	2		NORTHUMBERLAND TAX COLLECTION DISTRICT
490503	NORTHUMBERLAND	ROCKEFELLER TWP	SHIKELLAMY S D	1	0.5	0.95	0	0	0	0	0	0	2			NORTHUMBERLAND TAX COLLECTION DISTRICT
490504	NORTHUMBERLAND	SNYDERTOWN BORO	SHIKELLAMY S D	1	0.5	0.95	0	0	0	0	0	0	2			NORTHUMBERLAND TAX COLLECTION DISTRICT
490505	NORTHUMBERLAND	SUNBURY CITY	SHIKELLAMY S D	1	0.5	0.95	0	0	52	0	12000	0	2	287		NORTHUMBERLAND TAX COLLECTION DISTRICT
490506	NORTHUMBERLAND	UPPER AUGUSTA TWP	SHIKELLAMY S D	0.5	0.5	0.95	0	0	0	0	0	0	2			NORTHUMBERLAND TAX COLLECTION DISTRICT
490601	MONTOUR	ANTHONY TWP	WARRIOR RUN S D	1	0.5	1.3	0	0	0	0	0	0	2			NORTHUMBERLAND TAX COLLECTION DISTRICT
490602	MONTOUR	LIMESTONE TWP	WARRIOR RUN S D	0	0.5	1.3	0	0	0	0	0	0	2			NORTHUMBERLAND TAX COLLECTION DISTRICT
490603	NORTHUMBERLAND	DELAWARE TWP	WARRIOR RUN S D	0	0.5	1.3	0	0	10	0	0	0	2	78		NORTHUMBERLAND TAX COLLECTION DISTRICT
490604	NORTHUMBERLAND	LEWIS TWP	WARRIOR RUN S D	1	0.5	1.3	0	0	52	0	12000	0	2	2		NORTHUMBERLAND TAX COLLECTION DISTRICT
490605	NORTHUMBERLAND	MCEWENSVILLE BORO	WARRIOR RUN S D	1	0.5	1.3	0	0	0	0	0	0	2			NORTHUMBERLAND TAX COLLECTION DISTRICT
490606	NORTHUMBERLAND	TURBOTVILLE BORO	WARRIOR RUN S D	0.5	0.5	1.3	0	0	10	0	0	0	2	296		NORTHUMBERLAND TAX COLLECTION DISTRICT
490607	NORTHUMBERLAND	WATSONTOWN BORO	WARRIOR RUN S D	1	0.5	1.3	0	0	52	0	12000	0	2	318		NORTHUMBERLAND TAX COLLECTION DISTRICT
490608	UNION	GREGG TWP	WARRIOR RUN S D	1	0.5	1.3	0	0	52	0	12000	0	2	134		NORTHUMBERLAND TAX COLLECTION DISTRICT
500101	JUNIATA	GREENWOOD TWP	GREENWOOD S D	1	0.5	1.25	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500102	PERRY	GREENWOOD TWP	GREENWOOD S D	1	0.5	1.25	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500103	PERRY	LIVERPOOL BORO	GREENWOOD S D	1	0.5	1.25	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500104	PERRY	LIVERPOOL TWP	GREENWOOD S D	1	0.5	1.25	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500105	PERRY	MILLERSTOWN BORO	GREENWOOD S D	1	0.5	1.25	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500106	PERRY	TUSCARORA TWP	GREENWOOD S D	1	0.5	1.25	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500201	PERRY	BUFFALO TWP	NEWPORT S D	0	0.5	1.1	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500202	PERRY	HOWE TWP	NEWPORT S D	1	0.5	1.1	0	0	52	0	12000	0	6	6		PERRY TAX COLLECTION DISTRICT
500203	PERRY	JUNIATA TWP	NEWPORT S D	1	0.5	1.1	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500204	PERRY	MILLER TWP	NEWPORT S D	0	0.5	1.1	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500205	PERRY	NEWPORT BORO	NEWPORT S D	0.5	0.5	1.1	0	0	52	0	12000	0	6	6		PERRY TAX COLLECTION DISTRICT
500206	PERRY	OLIVER TWP	NEWPORT S D	1	0.5	1.1	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500301	DAUPHIN	REED TWP	SUSQUENITA S D	1	0.5	1.3	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500302	PERRY	DUNCANNON BORO	SUSQUENITA S D	1	0.5	1.3	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500303	PERRY	MARYSVILLE BORO	SUSQUENITA S D	1	0.5	1.3	0	0	52	0	12000	0	6	6		PERRY TAX COLLECTION DISTRICT
500304	PERRY	NEW BUFFALO BORO	SUSQUENITA S D	1	0.5	1.3	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500305	PERRY	PENN TWP	SUSQUENITA S D	1	0.5	1.3	0	0	52	0	12000	0	6	6		PERRY TAX COLLECTION DISTRICT
500306	PERRY	RYE TWP	SUSQUENITA S D	1	0.5	1.3	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500307	PERRY	WATTS TWP	SUSQUENITA S D	1	0.5	1.3	0	0	10	0	0	0	6	6		PERRY TAX COLLECTION DISTRICT
500308	PERRY	WHEATFIELD TWP	SUSQUENITA S D	0	0.5	1.3	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500401	PERRY	BLAIN BORO	WEST PERRY S D	1	0.5	1.2	0	0	52	0	12000	0	6	6		PERRY TAX COLLECTION DISTRICT
500402	PERRY	BLOOMFIELD BORO	WEST PERRY S D	1	0.5	1.2	0	0	52	0	12000	0	6	6		PERRY TAX COLLECTION DISTRICT
500403	PERRY	CARROLL TWP	WEST PERRY S D	1	0.5	1.2	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500404	PERRY	CENTRE TWP	WEST PERRY S D	1	0.5	1.2	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500405	PERRY	JACKSON TWP	WEST PERRY S D	1	0.5	1.2	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500406	PERRY	LANDISBURG BORO	WEST PERRY S D	1	0.5	1.2	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500407	PERRY	NORTHEAST MADISON TWP	WEST PERRY S D	1	0.5	1.2	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500408	PERRY	SAVILLE TWP	WEST PERRY S D	1	0.5	1.2	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500409	PERRY	SOUTHWEST MADISON TWP	WEST PERRY S D	1	0.5	1.2	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500410	PERRY	SPRING TWP	WEST PERRY S D	1	0.5	1.2	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500411	PERRY	TOBOYNE TWP	WEST PERRY S D	1	0.5	1.2	0	0	0	0	0	0	6			PERRY TAX COLLECTION DISTRICT
500412	PERRY	TYRONE TWP	WEST PERRY S D	0	0.5	1.2	0	0	52	0	12000	0	6	6		PERRY TAX COLLECTION DISTRICT
510101	PHILADELPHIA	PHILADELPHIA CITY	PHILADELPHIA CITY S D	3.425	3.735	0	0	0	0	0	0	0	237			PHILADELPHIA CITY *
520101	PIKE	DELAWARE TWP	DELAWARE VALLEY S D	0	0	0	0	0	0	0	0	0	0			PIKE TAX COLLECTION DISTRICT
520102	PIKE	DINGMAN TWP	DELAWARE VALLEY S D	0	0	0	0	0	0	0	0	0	0			PIKE TAX COLLECTION DISTRICT
520103	PIKE	MATAMORAS BORO	DELAWARE VALLEY S D	1	1	0	0	0	0	0	0	0	0			PIKE TAX COLLECTION DISTRICT
520104	PIKE	MILFORD BORO	DELAWARE VALLEY S D	1	1	0	0	0	52	0	12000	0	0	0		PIKE TAX COLLECTION DISTRICT
520105	PIKE	MILFORD TWP	DELAWARE VALLEY S D	0	0	0	0	0	0	0	0	0	0			PIKE TAX COLLECTION DISTRICT
520106	PIKE	SHOHOLA TWP	DELAWARE VALLEY S D	0	0	0	0	0	0	0	0	0	0			PIKE TAX COLLECTION DISTRICT
520107	PIKE	WESTFALL TWP	DELAWARE VALLEY S D	1	1	0	0	0	52	0	12000	0	0	0		PIKE TAX COLLECTION DISTRICT
520201	PIKE	BLOOMING GROVE TWP	WALLENPAUPACK AREA S D	0	0	0	0	0	0	0	0	0	0			PIKE TAX COLLECTION DISTRICT
520202	PIKE	GREENE TWP	WALLENPAUPACK AREA S D	0	0	0	0	0	0	0	0	0	0			PIKE TAX COLLECTION DISTRICT
520203	PIKE	LACKAWAXEN TWP	WALLENPAUPACK AREA S D	0	0	0	0	0	0	0	0	0	0			PIKE TAX COLLECTION DISTRICT
520204	PIKE	PALMYRA TWP	WALLENPAUPACK AREA S D	0	0	0	0	0	0	0	0	0	0			PIKE TAX COLLECTION DISTRICT
520205	WAYNE	DREHER TWP	WALLENPAUPACK AREA S D	1	1	0	0	0	0	0	0	0	0			PIKE TAX COLLECTION DISTRICT
520206	WAYNE	HAWLEY BORO	WALLENPAUPACK AREA S D	0	0	0	0	0	0	0	0	0	0			PIKE TAX COLLECTION DISTRICT
520207	WAYNE	PALMYRA TWP	WALLENPAUPACK AREA S D	0	0	0	0	0	0	0	0	0	0			PIKE TAX COLLECTION DISTRICT
520208	WAYNE	PAUPACK TWP	WALLENPAUPACK AREA S D	0	0	0	0	0	0	0	0	0	0			PIKE TAX COLLECTION DISTRICT
520209	WAYNE	TEXAS TWP	WALLENPAUPACK AREA S D	0	0	0	0	0	10	0	0	0	0	289		PIKE TAX COLLECTION DISTRICT
530101	POTTER	AUSTIN BORO	AUSTIN AREA S D	1	0.5	0.5	0	0	10	0	0	0	0	19		POTTER TAX COLLECTION DISTRICT
530102	POTTER	KEATING TWP	AUSTIN AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530103	POTTER	PORTAGE TWP	AUSTIN AREA S D	0.5	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530104	POTTER	SYLVANIA TWP	AUSTIN AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530105	POTTER	WHARTON TWP	AUSTIN AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530201	POTTER	ALLEGANY TWP	COUDERSPORT AREA S D	1	0.5	0.5	0	0	0	10	0	0	0		0	POTTER TAX COLLECTION DISTRICT
530202	POTTER	COUDERSPORT BORO	COUDERSPORT AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	POTTER TAX COLLECTION DISTRICT
530203	POTTER	EULALIA TWP	COUDERSPORT AREA S D	1	0.5	0.5	0	0	0	10	0	0	0		0	POTTER TAX COLLECTION DISTRICT
530204	POTTER	HEBRON TWP	COUDERSPORT AREA S D	1	0.5	0.5	0	0	5	5	5000	0	0	0	0	POTTER TAX COLLECTION DISTRICT
530205	POTTER	HOMER TWP	COUDERSPORT AREA S D	0.5	0.5	0.5	0	0	0	5	0	0	0		0	POTTER TAX COLLECTION DISTRICT
530206	POTTER	SUMMIT TWP	COUDERSPORT AREA S D	0.5	0.5	0.5	0	0	0	5	0	0	0		0	POTTER TAX COLLECTION DISTRICT
530207	POTTER	SWEDEN TWP	COUDERSPORT AREA S D	0	0.5	0.5	0	0	5	5	0	0	0	0	0	POTTER TAX COLLECTION DISTRICT
530301	POTTER	ABBOTT TWP	GALETON AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530302	POTTER	GALETON BORO	GALETON AREA S D	0.5	0.5	0.5	0	0	10	0	0	0	0	118		POTTER TAX COLLECTION DISTRICT
530303	POTTER	HECTOR TWP	GALETON AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530304	POTTER	PIKE TWP	GALETON AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530305	POTTER	WEST BRANCH TWP	GALETON AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530306	TIOGA	ELK TWP	GALETON AREA S D	0	0	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530307	TIOGA	GAINES TWP	GALETON AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530401	POTTER	ALLEGANY TWP	NORTHERN POTTER S D	1	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530402	POTTER	BINGHAM TWP	NORTHERN POTTER S D	1	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530403	POTTER	GENESEE TWP	NORTHERN POTTER S D	1	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530404	POTTER	HARRISON TWP	NORTHERN POTTER S D	1	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530405	POTTER	HECTOR TWP	NORTHERN POTTER S D	0	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530406	POTTER	ULYSSES BORO	NORTHERN POTTER S D	1	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530407	POTTER	ULYSSES TWP	NORTHERN POTTER S D	0	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530501	MCKEAN	CERES TWP	OSWAYO VALLEY S D	1	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530502	POTTER	CLARA TWP	OSWAYO VALLEY S D	0	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530503	POTTER	OSWAYO BORO	OSWAYO VALLEY S D	0	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530504	POTTER	OSWAYO TWP	OSWAYO VALLEY S D	1	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530505	POTTER	SHARON TWP	OSWAYO VALLEY S D	1	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
530506	POTTER	SHINGLEHOUSE BORO	OSWAYO VALLEY S D	1	0.5	0.5	0	0	0	0	0	0	0			POTTER TAX COLLECTION DISTRICT
540101	SCHUYLKILL	AUBURN BORO	BLUE MOUNTAIN S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540102	SCHUYLKILL	CRESSONA BORO	BLUE MOUNTAIN S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540103	SCHUYLKILL	DEER LAKE BORO	BLUE MOUNTAIN S D	0	0.5	0.5	0	0	5	5	0	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540104	SCHUYLKILL	EAST BRUNSWICK TWP	BLUE MOUNTAIN S D	0	0.5	0.5	0	0	5	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540105	SCHUYLKILL	NEW RINGGOLD BORO	BLUE MOUNTAIN S D	0	0.5	0.5	0	0	5	5	0	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540106	SCHUYLKILL	NORTH MANHEIM TWP	BLUE MOUNTAIN S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540107	SCHUYLKILL	ORWIGSBURG BORO	BLUE MOUNTAIN S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540108	SCHUYLKILL	WAYNE TWP	BLUE MOUNTAIN S D	0	0.5	0.5	0	0	5	5	0	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540109	SCHUYLKILL	WEST BRUNSWICK TWP	BLUE MOUNTAIN S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540201	SCHUYLKILL	DELANO TWP	MAHANOY AREA S D	1	0.5	0.5	0	0	47	5	12000	10000	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540202	SCHUYLKILL	GILBERTON BORO	MAHANOY AREA S D	0.5	0.5	0.5	0	0	47	5	12000	10000	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540203	SCHUYLKILL	MAHANOY CITY BORO	MAHANOY AREA S D	1	1.5	0.5	12000	0	47	5	12000	10000	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540204	SCHUYLKILL	MAHANOY TWP	MAHANOY AREA S D	1	0.5	0.5	0	0	47	5	12000	10000	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540205	SCHUYLKILL	RUSH TWP	MAHANOY AREA S D	1	0.5	0.5	0	0	47	5	12000	10000	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540206	SCHUYLKILL	RYAN TWP	MAHANOY AREA S D	1	0.5	0.5	0	0	47	5	12000	10000	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540301	SCHUYLKILL	BRANCH TWP	MINERSVILLE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540302	SCHUYLKILL	CASS TWP	MINERSVILLE AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	49	0	SCHUYLKILL TAX COLLECTION DISTRICT
540303	SCHUYLKILL	FOSTER TWP	MINERSVILLE AREA S D	0	0.5	0.5	0	0	25	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540304	SCHUYLKILL	MINERSVILLE BORO	MINERSVILLE AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540305	SCHUYLKILL	REILLY TWP	MINERSVILLE AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540401	COLUMBIA	CONYNGHAM TWP	NORTH SCHUYLKILL S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540402	SCHUYLKILL	ASHLAND BORO	NORTH SCHUYLKILL S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540403	SCHUYLKILL	BUTLER TWP	NORTH SCHUYLKILL S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540404	SCHUYLKILL	FRACKVILLE BORO	NORTH SCHUYLKILL S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540405	SCHUYLKILL	GIRARDVILLE BORO	NORTH SCHUYLKILL S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540406	SCHUYLKILL	GORDON BORO	NORTH SCHUYLKILL S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540407	SCHUYLKILL	RINGTOWN BORO	NORTH SCHUYLKILL S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540408	SCHUYLKILL	UNION TWP	NORTH SCHUYLKILL S D	1	0.5	0.5	0	0	0	10	0	0	0		0	SCHUYLKILL TAX COLLECTION DISTRICT
540501	SCHUYLKILL	FRAILEY TWP	PINE GROVE AREA S D	0	0.5	0.5	0	0	47	5	12000	0	0	115	0	SCHUYLKILL TAX COLLECTION DISTRICT
540502	SCHUYLKILL	PINE GROVE BORO	PINE GROVE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540503	SCHUYLKILL	PINE GROVE TWP	PINE GROVE AREA S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540504	SCHUYLKILL	TREMONT BORO	PINE GROVE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540505	SCHUYLKILL	TREMONT TWP	PINE GROVE AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540506	SCHUYLKILL	WASHINGTON TWP	PINE GROVE AREA S D	1	0.5	0.5	0	0	10	5	0	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540601	SCHUYLKILL	MECHANICSVILLE BORO	POTTSVILLE AREA S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540602	SCHUYLKILL	MT CARBON BORO	POTTSVILLE AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	202	0	SCHUYLKILL TAX COLLECTION DISTRICT
540603	SCHUYLKILL	NORWEGIAN TWP	POTTSVILLE AREA S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540604	SCHUYLKILL	PALO ALTO BORO	POTTSVILLE AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540605	SCHUYLKILL	PORT CARBON BORO	POTTSVILLE AREA S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540606	SCHUYLKILL	POTTSVILLE CITY	POTTSVILLE AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540701	SCHUYLKILL	BLYTHE TWP	SAINT CLAIR AREA S D	0	0.5	0.5	0	0	5	5	0	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540702	SCHUYLKILL	EAST NORWEGIAN TWP	SAINT CLAIR AREA S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540703	SCHUYLKILL	MIDDLEPORT BORO	SAINT CLAIR AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540704	SCHUYLKILL	NEW CASTLE TWP	SAINT CLAIR AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540705	SCHUYLKILL	NEW PHILADELPHIA BORO	SAINT CLAIR AREA S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540706	SCHUYLKILL	ST CLAIR BORO	SAINT CLAIR AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540801	SCHUYLKILL	SHENANDOAH BORO	SHENANDOAH VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540802	SCHUYLKILL	WEST MAHANOY TWP	SHENANDOAH VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540901	SCHUYLKILL	LANDINGVILLE BORO	SCHUYLKILL HAVEN A S D	0	0.5	0.5	0	0	5	5	0	5000	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540902	SCHUYLKILL	PORT CLINTON BORO	SCHUYLKILL HAVEN A S D	0	0.5	0.5	0	0	0	5	0	5000	0		0	SCHUYLKILL TAX COLLECTION DISTRICT
540903	SCHUYLKILL	SCHUYLKILL HAVEN BORO	SCHUYLKILL HAVEN A S D	0	0.5	0.5	0	0	47	5	12000	5000	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
540904	SCHUYLKILL	SOUTH MANHEIM TWP	SCHUYLKILL HAVEN A S D	0	0.5	0.5	0	0	0	5	0	5000	0		0	SCHUYLKILL TAX COLLECTION DISTRICT
541001	SCHUYLKILL	RUSH TWP	TAMAQUA AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
541002	SCHUYLKILL	SCHUYLKILL TWP	TAMAQUA AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
541003	SCHUYLKILL	TAMAQUA BORO	TAMAQUA AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
541004	SCHUYLKILL	WALKER TWP	TAMAQUA AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
541005	SCHUYLKILL	WEST PENN TWP	TAMAQUA AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	SCHUYLKILL TAX COLLECTION DISTRICT
541101	SCHUYLKILL	BARRY TWP	TRI-VALLEY S D	0	0.5	0.5	0	0	0	10	0	0	0		27	SCHUYLKILL TAX COLLECTION DISTRICT
541102	SCHUYLKILL	ELDRED TWP	TRI-VALLEY S D	0	0.5	0.5	0	0	0	10	0	0	0		27	SCHUYLKILL TAX COLLECTION DISTRICT
541103	SCHUYLKILL	HEGINS TWP	TRI-VALLEY S D	0.5	0.5	0.5	0	0	0	10	0	0	0		27	SCHUYLKILL TAX COLLECTION DISTRICT
541104	SCHUYLKILL	HUBLEY TWP	TRI-VALLEY S D	0	0.5	0.5	0	0	0	10	0	0	0		27	SCHUYLKILL TAX COLLECTION DISTRICT
541105	SCHUYLKILL	UPPER MAHANTANGO TWP	TRI-VALLEY S D	0	0.5	0.5	0	0	0	10	0	0	0		27	SCHUYLKILL TAX COLLECTION DISTRICT
550101	SNYDER	ADAMS TWP	MIDD-WEST S D	0.5	0.5	1.8	0	0	0	0	0	0	0			SNYDER TAX COLLECTION DISTRICT
550102	SNYDER	BEAVER TWP	MIDD-WEST S D	1	0.5	1.8	0	0	52	0	12000	0	0	0		SNYDER TAX COLLECTION DISTRICT
550103	SNYDER	BEAVERTOWN BORO	MIDD-WEST S D	1	0.5	1.8	0	0	52	0	12000	0	0	0		SNYDER TAX COLLECTION DISTRICT
550104	SNYDER	CENTER TWP	MIDD-WEST S D	1	0.5	1.8	0	0	10	0	0	0	0	51		SNYDER TAX COLLECTION DISTRICT
550105	SNYDER	FRANKLIN TWP	MIDD-WEST S D	0.5	0.5	1.8	0	0	10	0	0	0	0	0		SNYDER TAX COLLECTION DISTRICT
550106	SNYDER	MCCLURE BORO	MIDD-WEST S D	1	0.5	1.8	0	0	52	0	12000	0	0	0		SNYDER TAX COLLECTION DISTRICT
550107	SNYDER	MIDDLEBURG BORO	MIDD-WEST S D	0.5	0.5	1.8	0	0	52	0	12000	0	0	191		SNYDER TAX COLLECTION DISTRICT
550108	SNYDER	MIDDLECREEK TWP	MIDD-WEST S D	0.5	0.5	1.8	0	0	52	0	12000	0	0	0		SNYDER TAX COLLECTION DISTRICT
550109	SNYDER	PERRY TWP	MIDD-WEST S D	1	0.5	1.8	0	0	0	0	0	0	0			SNYDER TAX COLLECTION DISTRICT
550110	SNYDER	SPRING TWP	MIDD-WEST S D	1	0.5	1.8	0	0	52	0	12000	0	0	284		SNYDER TAX COLLECTION DISTRICT
550111	SNYDER	WEST BEAVER TWP	MIDD-WEST S D	0	0.5	1.8	0	0	0	0	0	0	0			SNYDER TAX COLLECTION DISTRICT
550112	SNYDER	WEST PERRY TWP	MIDD-WEST S D	0	0.5	1.8	0	0	0	0	0	0	0			SNYDER TAX COLLECTION DISTRICT
550201	SNYDER	CHAPMAN TWP	SELINSGROVE AREA S D	0	0.5	1.6	0	0	0	0	0	0	0			SNYDER TAX COLLECTION DISTRICT
550202	SNYDER	FREEBURG BORO	SELINSGROVE AREA S D	1	0.5	1.6	0	0	10	0	0	0	0	117		SNYDER TAX COLLECTION DISTRICT
550203	SNYDER	JACKSON TWP	SELINSGROVE AREA S D	1	0.5	1.6	0	0	0	0	0	0	0			SNYDER TAX COLLECTION DISTRICT
550204	SNYDER	MONROE TWP	SELINSGROVE AREA S D	1	0.5	1.6	0	0	52	0	12000	0	0	193		SNYDER TAX COLLECTION DISTRICT
550205	SNYDER	PENN TWP	SELINSGROVE AREA S D	1	0.5	1.6	0	0	52	0	12000	0	0	0		SNYDER TAX COLLECTION DISTRICT
550206	SNYDER	SELINSGROVE BORO	SELINSGROVE AREA S D	1	0.5	1.6	0	0	52	0	12000	0	0	0		SNYDER TAX COLLECTION DISTRICT
550207	SNYDER	SHAMOKIN DAM BORO	SELINSGROVE AREA S D	1	0.5	1.6	0	0	52	0	12000	0	0	269		SNYDER TAX COLLECTION DISTRICT
550208	SNYDER	UNION TWP	SELINSGROVE AREA S D	1	0.5	1.6	0	0	0	0	0	0	0			SNYDER TAX COLLECTION DISTRICT
550209	SNYDER	WASHINGTON TWP	SELINSGROVE AREA S D	0	0.5	1.6	0	0	0	0	0	0	0			SNYDER TAX COLLECTION DISTRICT
560101	SOMERSET	ALLEGHENY TWP	BERLIN BROTHERSVALLEY SD	0.5	0.5	0.5	0	5000	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560102	SOMERSET	BERLIN BORO	BERLIN BROTHERSVALLEY SD	0.5	0.5	0.5	0	5000	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560103	SOMERSET	BROTHERSVALLEY TWP	BERLIN BROTHERSVALLEY SD	1	0.5	0.5	0	5000	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560104	SOMERSET	FAIRHOPE TWP	BERLIN BROTHERSVALLEY SD	0	0.5	0.5	0	5000	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560105	SOMERSET	NEW BALTIMORE BORO	BERLIN BROTHERSVALLEY SD	0	0.5	0.5	0	5000	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560106	SOMERSET	NORTHAMPTON TWP	BERLIN BROTHERSVALLEY SD	1	0.5	0.5	0	5000	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560201	SOMERSET	BENSON BORO	CONEMAUGH TWP AREA S D	0	0.5	0.5	0	0	5	5	0	0	2	2	2	SOMERSET TAX COLLECTION DISTRICT
560202	SOMERSET	CONEMAUGH TWP	CONEMAUGH TWP AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	2	2	2	SOMERSET TAX COLLECTION DISTRICT
560203	SOMERSET	PAINT TWP	CONEMAUGH TWP AREA S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	SOMERSET TAX COLLECTION DISTRICT
560302	SOMERSET	GARRETT BORO	MEYERSDALE AREA S D	0	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560303	SOMERSET	GREENVILLE TWP	MEYERSDALE AREA S D	1	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560304	SOMERSET	LARIMER TWP	MEYERSDALE AREA S D	0	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560305	SOMERSET	MEYERSDALE BORO	MEYERSDALE AREA S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		SOMERSET TAX COLLECTION DISTRICT
560306	SOMERSET	SOUTHAMPTON TWP	MEYERSDALE AREA S D	0	0	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560307	SOMERSET	SUMMIT TWP	MEYERSDALE AREA S D	0.5	0.5	0.5	0	0	52	0	12000	0	2	2		SOMERSET TAX COLLECTION DISTRICT
560308	SOMERSET	WELLERSBURG BORO	MEYERSDALE AREA S D	0	0	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560401	SOMERSET	BOSWELL BORO	NORTH STAR S D	0	0.5	0.5	0	0	40	0	12000	0	2	2		SOMERSET TAX COLLECTION DISTRICT
560402	SOMERSET	HOOVERSVILLE BORO	NORTH STAR S D	0	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560403	SOMERSET	JENNER TWP	NORTH STAR S D	0.5	0.5	0.5	0	0	10	0	0	0	2	2		SOMERSET TAX COLLECTION DISTRICT
560404	SOMERSET	JENNERSTOWN BORO	NORTH STAR S D	0.5	0.5	0.5	0	0	52	0	12000	0	2	2		SOMERSET TAX COLLECTION DISTRICT
560405	SOMERSET	QUEMAHONING TWP	NORTH STAR S D	0.5	0.5	0.5	0	0	10	0	0	0	2	2		SOMERSET TAX COLLECTION DISTRICT
560406	SOMERSET	STOYSTOWN BORO	NORTH STAR S D	0	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560501	SOMERSET	BLACK TWP	ROCKWOOD AREA S D	1	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560502	SOMERSET	CASSELMAN BORO	ROCKWOOD AREA S D	0	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560503	SOMERSET	MIDDLECREEK TWP	ROCKWOOD AREA S D	1	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560504	SOMERSET	MILFORD TWP	ROCKWOOD AREA S D	0	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560505	SOMERSET	NEW CENTERVILLE BORO	ROCKWOOD AREA S D	1	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560506	SOMERSET	ROCKWOOD BORO	ROCKWOOD AREA S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		SOMERSET TAX COLLECTION DISTRICT
560507	SOMERSET	SEVEN SPRINGS BORO	ROCKWOOD AREA S D	0	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560508	SOMERSET	UPPER TURKEYFOOT TWP	ROCKWOOD AREA S D	0	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560601	SOMERSET	ELK LICK TWP	SALISBURY-ELK LICK S D	1	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560602	SOMERSET	SALISBURY BORO	SALISBURY-ELK LICK S D	0	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560701	SOMERSET	CENTRAL CITY BORO	SHADE-CENTRAL CITY S D	1	0.5	0.5	0	0	5	5	0	0	2	2	52	SOMERSET TAX COLLECTION DISTRICT
560702	SOMERSET	SHADE TWP	SHADE-CENTRAL CITY S D	0	0.5	0.5	0	0	5	5	0	0	2	267	268	SOMERSET TAX COLLECTION DISTRICT
560801	SOMERSET	INDIAN LAKE BORO	SHANKSVILLE-STNYCRK S D	0	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560802	SOMERSET	SHANKSVILLE BORO	SHANKSVILLE-STNYCRK S D	0	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560803	SOMERSET	STONYCREEK TWP	SHANKSVILLE-STNYCRK S D	1	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
560901	SOMERSET	JEFFERSON TWP	SOMERSET AREA S D	1	0.5	0.5	0	0	0	5	0	0	2		2	SOMERSET TAX COLLECTION DISTRICT
560902	SOMERSET	LINCOLN TWP	SOMERSET AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	SOMERSET TAX COLLECTION DISTRICT
560903	SOMERSET	SOMERSET BORO	SOMERSET AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	2	2	2	SOMERSET TAX COLLECTION DISTRICT
560904	SOMERSET	SOMERSET TWP	SOMERSET AREA S D	0.5	0.5	0.5	0	0	0	5	0	0	2		2	SOMERSET TAX COLLECTION DISTRICT
561001	SOMERSET	ADDISON BORO	TURKEYFT VLLY AREA SD	0	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
561002	SOMERSET	ADDISON TWP	TURKEYFT VLLY AREA SD	0	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
561003	SOMERSET	CONFLUENCE BORO	TURKEYFT VLLY AREA SD	0	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
561004	SOMERSET	LOWER TURKEYFOOT TWP	TURKEYFT VLLY AREA SD	1	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
561005	SOMERSET	URSINA BORO	TURKEYFT VLLY AREA SD	1	0.5	0.5	0	0	0	0	0	0	2			SOMERSET TAX COLLECTION DISTRICT
561101	CAMBRIA	SCALP LEVEL BORO	WINDBER AREA S D	0	0.5	0.5	0	0	5	5	0	0	2	2	2	SOMERSET TAX COLLECTION DISTRICT
561102	SOMERSET	OGLE TWP	WINDBER AREA S D	1	0.5	0.5	0	0	0	10	0	0	2		2	SOMERSET TAX COLLECTION DISTRICT
561103	SOMERSET	PAINT BORO	WINDBER AREA S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	SOMERSET TAX COLLECTION DISTRICT
561104	SOMERSET	PAINT TWP	WINDBER AREA S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	SOMERSET TAX COLLECTION DISTRICT
561105	SOMERSET	WINDBER BORO	WINDBER AREA S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	SOMERSET TAX COLLECTION DISTRICT
570101	SULLIVAN	CHERRY TWP	SULLIVAN COUNTY S D	0	0.5	0.5	0	0	0	0	0	0	0			SULLIVAN TAX COLLECTION DISTRICT
570102	SULLIVAN	COLLEY TWP	SULLIVAN COUNTY S D	0	0.5	0.5	0	0	0	0	0	0	0			SULLIVAN TAX COLLECTION DISTRICT
570103	SULLIVAN	DAVIDSON TWP	SULLIVAN COUNTY S D	0	0.5	0.5	0	0	0	0	0	0	0			SULLIVAN TAX COLLECTION DISTRICT
570104	SULLIVAN	DUSHORE BORO	SULLIVAN COUNTY S D	1	0.5	0.5	0	0	0	0	0	0	0			SULLIVAN TAX COLLECTION DISTRICT
570105	SULLIVAN	EAGLES MERE BORO	SULLIVAN COUNTY S D	0	0.5	0.5	0	0	0	0	0	0	0			SULLIVAN TAX COLLECTION DISTRICT
570106	SULLIVAN	ELKLAND TWP	SULLIVAN COUNTY S D	0	0.5	0.5	0	0	0	0	0	0	0			SULLIVAN TAX COLLECTION DISTRICT
570107	SULLIVAN	FORKS TWP	SULLIVAN COUNTY S D	0	0.5	0.5	0	0	0	0	0	0	0			SULLIVAN TAX COLLECTION DISTRICT
570108	SULLIVAN	FORKSVILLE BORO	SULLIVAN COUNTY S D	0	0.5	0.5	0	0	0	0	0	0	0			SULLIVAN TAX COLLECTION DISTRICT
570109	SULLIVAN	FOX TWP	SULLIVAN COUNTY S D	0	0.5	0.5	0	0	0	0	0	0	0			SULLIVAN TAX COLLECTION DISTRICT
570110	SULLIVAN	HILLSGROVE TWP	SULLIVAN COUNTY S D	0	0.5	0.5	0	0	0	0	0	0	0			SULLIVAN TAX COLLECTION DISTRICT
570111	SULLIVAN	LAPORTE BORO	SULLIVAN COUNTY S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		SULLIVAN TAX COLLECTION DISTRICT
570112	SULLIVAN	LAPORTE TWP	SULLIVAN COUNTY S D	0	0.5	0.5	0	0	0	0	0	0	0			SULLIVAN TAX COLLECTION DISTRICT
570113	SULLIVAN	SHREWSBURY TWP	SULLIVAN COUNTY S D	0	0.5	0.5	0	0	0	0	0	0	0			SULLIVAN TAX COLLECTION DISTRICT
580101	SUSQUEHANNA	GREAT BEND BORO	BLUE RIDGE S D	0	0	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580102	SUSQUEHANNA	GREAT BEND TWP	BLUE RIDGE S D	0	0	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580103	SUSQUEHANNA	HALLSTEAD BORO	BLUE RIDGE S D	0	0	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580104	SUSQUEHANNA	JACKSON TWP	BLUE RIDGE S D	0	0	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580105	SUSQUEHANNA	NEW MILFORD BORO	BLUE RIDGE S D	1	1	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580106	SUSQUEHANNA	NEW MILFORD TWP	BLUE RIDGE S D	1	1	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580201	SUSQUEHANNA	AUBURN TWP	ELK LAKE S D	1	0.5	0.5	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580202	SUSQUEHANNA	DIMOCK TWP	ELK LAKE S D	1	0.5	0.5	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580203	SUSQUEHANNA	MIDDLETOWN TWP	ELK LAKE S D	1	0.5	0.5	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580204	SUSQUEHANNA	RUSH TWP	ELK LAKE S D	1	0.5	0.5	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580205	SUSQUEHANNA	SPRINGVILLE TWP	ELK LAKE S D	1	0.5	0.5	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580206	WYOMING	MESHOPPEN BORO	ELK LAKE S D	1	0.5	0.5	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580207	WYOMING	MESHOPPEN TWP	ELK LAKE S D	1	0.5	0.5	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580301	LACKAWANNA	VANDLING BORO	FOREST CITY REGN S D	0.5	0.5	0.5	0	0	52	0	12000	0	0	311		SUSQUEHANNA TAX COLLECTION DISTRICT
580302	SUSQUEHANNA	FOREST CITY BORO	FOREST CITY REGN S D	0.5	0.5	0.5	0	0	10	0	0	0	0	110		SUSQUEHANNA TAX COLLECTION DISTRICT
580303	SUSQUEHANNA	HERRICK TWP	FOREST CITY REGN S D	0	0.5	0.5	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580304	SUSQUEHANNA	UNIONDALE BORO	FOREST CITY REGN S D	0.5	0.5	0.5	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580305	WAYNE	CLINTON TWP	FOREST CITY REGN S D	0.5	0.5	0.5	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580306	WAYNE	MT PLEASANT TWP	FOREST CITY REGN S D	0	0.5	0.5	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580401	SUSQUEHANNA	APOLACON TWP	MONTROSE AREA S D	0	0	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580402	SUSQUEHANNA	BRIDGEWATER TWP	MONTROSE AREA S D	1	1	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580403	SUSQUEHANNA	CHOCONUT TWP	MONTROSE AREA S D	0	0	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580404	SUSQUEHANNA	FOREST LAKE TWP	MONTROSE AREA S D	0	0	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580405	SUSQUEHANNA	FRANKLIN TWP	MONTROSE AREA S D	0	0	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580406	SUSQUEHANNA	FRIENDSVILLE BORO	MONTROSE AREA S D	0	0	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580407	SUSQUEHANNA	JESSUP TWP	MONTROSE AREA S D	1	1	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580408	SUSQUEHANNA	LIBERTY TWP	MONTROSE AREA S D	1	1	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580409	SUSQUEHANNA	LITTLE MEADOWS BORO	MONTROSE AREA S D	0	0	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580410	SUSQUEHANNA	MONTROSE BORO	MONTROSE AREA S D	1	1	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580411	SUSQUEHANNA	SILVER LAKE TWP	MONTROSE AREA S D	0	0	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580501	SUSQUEHANNA	BROOKLYN TWP	MOUNTAIN VIEW SCH DIST	1	0.5	0.5	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580502	SUSQUEHANNA	CLIFFORD TWP	MOUNTAIN VIEW SCH DIST	1	0.5	0.5	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580503	SUSQUEHANNA	GIBSON TWP	MOUNTAIN VIEW SCH DIST	1	0.5	0.5	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580504	SUSQUEHANNA	HARFORD TWP	MOUNTAIN VIEW SCH DIST	1	0.5	0.5	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580505	SUSQUEHANNA	HOP BOTTOM BORO	MOUNTAIN VIEW SCH DIST	0.5	0.5	0.5	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580506	SUSQUEHANNA	LATHROP TWP	MOUNTAIN VIEW SCH DIST	0	0.5	0.5	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580507	SUSQUEHANNA	LENOX TWP	MOUNTAIN VIEW SCH DIST	1	0.5	0.5	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580601	SUSQUEHANNA	ARARAT TWP	SUSQUEHANNA COMM S D	0	0	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580602	SUSQUEHANNA	HARMONY TWP	SUSQUEHANNA COMM S D	0	0	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580603	SUSQUEHANNA	LANESBORO BORO	SUSQUEHANNA COMM S D	1	1	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580604	SUSQUEHANNA	OAKLAND BORO	SUSQUEHANNA COMM S D	1	1	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580605	SUSQUEHANNA	OAKLAND TWP	SUSQUEHANNA COMM S D	0	0	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580606	SUSQUEHANNA	SUSQUEHANNA DEPOT BORO	SUSQUEHANNA COMM S D	0	0	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580607	SUSQUEHANNA	THOMPSON BORO	SUSQUEHANNA COMM S D	0	0	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580608	SUSQUEHANNA	THOMPSON TWP	SUSQUEHANNA COMM S D	0	0	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
580609	WAYNE	STARRUCCA BORO	SUSQUEHANNA COMM S D	0	0	0	0	0	0	0	0	0	0			SUSQUEHANNA TAX COLLECTION DISTRICT
590101	TIOGA	BROOKFIELD TWP	NORTHERN TIOGA S D	1	0.5	1.2	0	0	5	5	0	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590102	TIOGA	CHATHAM TWP	NORTHERN TIOGA S D	1	0.5	1.2	0	0	5	5	0	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590103	TIOGA	CLYMER TWP	NORTHERN TIOGA S D	1	0.5	1.2	0	0	47	5	12000	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590104	TIOGA	DEERFIELD TWP	NORTHERN TIOGA S D	1	0.5	1.2	0	0	5	5	0	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590105	TIOGA	ELKLAND BORO	NORTHERN TIOGA S D	1	0.5	1.2	0	0	47	5	12000	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590106	TIOGA	FARMINGTON TWP	NORTHERN TIOGA S D	1	0.5	1.2	0	0	5	5	0	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590107	TIOGA	JACKSON TWP	NORTHERN TIOGA S D	1	0.5	1.2	0	0	5	5	0	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590108	TIOGA	KNOXVILLE BORO	NORTHERN TIOGA S D	1	0.5	1.2	0	0	5	5	0	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590109	TIOGA	LAWRENCE TWP	NORTHERN TIOGA S D	1	0.5	1.2	0	0	5	5	0	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590110	TIOGA	LAWRENCEVILLE BORO	NORTHERN TIOGA S D	1	0.5	1.2	0	0	25	5	12000	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590111	TIOGA	NELSON TWP	NORTHERN TIOGA S D	1	0.5	1.2	0	0	0	5	0	0	2		2	TIOGA TAX COLLECTION DISTRICT
590112	TIOGA	OSCEOLA TWP	NORTHERN TIOGA S D	1	0.5	1.2	0	0	5	5	0	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590113	TIOGA	TIOGA BORO	NORTHERN TIOGA S D	1	0.5	1.2	0	0	47	5	12000	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590114	TIOGA	TIOGA TWP	NORTHERN TIOGA S D	1	0.5	1.2	0	0	5	5	0	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590115	TIOGA	WESTFIELD BORO	NORTHERN TIOGA S D	1	0.5	1.2	0	0	5	5	0	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590116	TIOGA	WESTFIELD TWP	NORTHERN TIOGA S D	1	0.5	1.2	0	0	47	5	12000	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590201	LYCOMING	COGAN HOUSE TWP	SOUTHERN TIOGA S D	0	0.5	1.2	0	0	0	0	0	0	2			TIOGA TAX COLLECTION DISTRICT
590202	LYCOMING	JACKSON TWP	SOUTHERN TIOGA S D	0	0	1.2	0	0	0	0	0	0	2			TIOGA TAX COLLECTION DISTRICT
590203	TIOGA	BLOSS TWP	SOUTHERN TIOGA S D	1	0.5	1.2	0	0	0	0	0	0	2			TIOGA TAX COLLECTION DISTRICT
590204	TIOGA	BLOSSBURG BORO	SOUTHERN TIOGA S D	1	0.5	1.2	0	0	52	0	12000	0	2	2		TIOGA TAX COLLECTION DISTRICT
590205	TIOGA	COVINGTON TWP	SOUTHERN TIOGA S D	1	0.5	1.2	0	0	0	0	0	0	2			TIOGA TAX COLLECTION DISTRICT
590206	TIOGA	HAMILTON TWP	SOUTHERN TIOGA S D	1	0.5	1.2	0	0	0	0	0	0	2			TIOGA TAX COLLECTION DISTRICT
590207	TIOGA	LIBERTY BORO	SOUTHERN TIOGA S D	1	0.5	1.2	0	0	0	0	0	0	2			TIOGA TAX COLLECTION DISTRICT
590208	TIOGA	LIBERTY TWP	SOUTHERN TIOGA S D	1	0.5	1.2	0	0	0	0	0	0	2			TIOGA TAX COLLECTION DISTRICT
590209	TIOGA	MANSFIELD BORO	SOUTHERN TIOGA S D	1	0.5	1.2	0	0	52	0	12000	0	2	2		TIOGA TAX COLLECTION DISTRICT
590210	TIOGA	MORRIS TWP	SOUTHERN TIOGA S D	1	0.5	1.2	0	0	0	0	0	0	2			TIOGA TAX COLLECTION DISTRICT
590211	TIOGA	PUTNAM TWP	SOUTHERN TIOGA S D	1	0.5	1.2	0	0	52	0	12000	0	2	2		TIOGA TAX COLLECTION DISTRICT
590212	TIOGA	RICHMOND TWP	SOUTHERN TIOGA S D	0	0.5	1.2	0	0	0	0	0	0	2			TIOGA TAX COLLECTION DISTRICT
590213	TIOGA	ROSEVILLE BORO	SOUTHERN TIOGA S D	1	0.5	1.2	0	0	0	0	0	0	2			TIOGA TAX COLLECTION DISTRICT
590214	TIOGA	RUTLAND TWP	SOUTHERN TIOGA S D	1	0.5	1.2	0	0	0	0	0	0	2			TIOGA TAX COLLECTION DISTRICT
590215	TIOGA	SULLIVAN TWP	SOUTHERN TIOGA S D	0	0.5	1.2	0	0	0	0	0	0	2			TIOGA TAX COLLECTION DISTRICT
590216	TIOGA	WARD TWP	SOUTHERN TIOGA S D	1	0.5	1.2	0	0	0	0	0	0	2			TIOGA TAX COLLECTION DISTRICT
590301	LYCOMING	PINE TWP	WELLSBORO AREA S D	1	0.5	1	0	0	5	5	0	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590302	TIOGA	CHARLESTON TWP	WELLSBORO AREA S D	1	0.5	1	0	0	5	5	0	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590303	TIOGA	DELMAR TWP	WELLSBORO AREA S D	1	0.5	1	0	0	5	5	12000	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590304	TIOGA	DUNCAN TWP	WELLSBORO AREA S D	0	0.5	1	0	0	5	5	0	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590305	TIOGA	MIDDLEBURY TWP	WELLSBORO AREA S D	1	0.5	1	0	0	5	5	0	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590306	TIOGA	SHIPPEN TWP	WELLSBORO AREA S D	0	0.5	1	0	0	5	5	0	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
590307	TIOGA	WELLSBORO BORO	WELLSBORO AREA S D	1	0.5	1	0	0	47	5	12000	0	2	2	2	TIOGA TAX COLLECTION DISTRICT
600101	UNION	EAST BUFFALO TWP	LEWISBURG AREA S D	0.5	0.5	1.5	0	0	52	0	12000	0	0	0		UNION TAX COLLECTION DISTRICT
600102	UNION	KELLY TWP	LEWISBURG AREA S D	1	0.5	1.5	0	0	52	0	12000	0	0	0		UNION TAX COLLECTION DISTRICT
600103	UNION	LEWISBURG BORO	LEWISBURG AREA S D	1	0.5	1.5	0	0	52	0	12000	0	0	0		UNION TAX COLLECTION DISTRICT
600104	UNION	UNION TWP	LEWISBURG AREA S D	0	0.5	1.5	0	0	0	0	0	0	0			UNION TAX COLLECTION DISTRICT
600201	UNION	BUFFALO TWP	MIFFLINBURG AREA S D	0	0.5	1.55	0	0	52	0	12000	0	0	0		UNION TAX COLLECTION DISTRICT
600202	UNION	HARTLETON BORO	MIFFLINBURG AREA S D	0	0.5	1.55	0	0	0	0	0	0	0			UNION TAX COLLECTION DISTRICT
600203	UNION	HARTLEY TWP	MIFFLINBURG AREA S D	1	0.5	1.55	0	0	52	0	12000	0	0	0		UNION TAX COLLECTION DISTRICT
600204	UNION	LEWIS TWP	MIFFLINBURG AREA S D	1	0.5	1.55	0	0	0	0	0	0	0			UNION TAX COLLECTION DISTRICT
600205	UNION	LIMESTONE TWP	MIFFLINBURG AREA S D	0	0.5	1.55	0	0	0	0	0	0	0			UNION TAX COLLECTION DISTRICT
600206	UNION	MIFFLINBURG BORO	MIFFLINBURG AREA S D	0.5	0.5	1.55	0	0	52	0	12000	0	0	0		UNION TAX COLLECTION DISTRICT
600207	UNION	NEW BERLIN BORO	MIFFLINBURG AREA S D	0	0.5	1.55	0	0	52	0	12000	0	0	0		UNION TAX COLLECTION DISTRICT
600208	UNION	UNION TWP	MIFFLINBURG AREA S D	0	0.5	1.55	0	0	0	0	0	0	0			UNION TAX COLLECTION DISTRICT
600209	UNION	WEST BUFFALO TWP	MIFFLINBURG AREA S D	0	0.5	1.55	0	0	0	0	0	0	0			UNION TAX COLLECTION DISTRICT
610101	VENANGO	CRANBERRY TWP	CRANBERRY AREA S D	1	0.5	0.5	0	0	42	10	12000	0	0	0	0	VENANGO TAX COLLECTION DISTRICT
610102	VENANGO	PINEGROVE TWP	CRANBERRY AREA S D	0.5	0.5	0.5	0	0	0	10	0	0	0		0	VENANGO TAX COLLECTION DISTRICT
610103	VENANGO	ROCKLAND TWP	CRANBERRY AREA S D	0	0.5	0.5	0	0	0	10	0	0	0		0	VENANGO TAX COLLECTION DISTRICT
610201	VENANGO	BARKEYVILLE BORO	FRANKLIN AREA S D	1	0.5	0.5	0	0	47	5	12000	1000	0	0	0	VENANGO TAX COLLECTION DISTRICT
610202	VENANGO	CANAL TWP	FRANKLIN AREA S D	1	0.5	0.5	0	0	0	10	0	1000	0		0	VENANGO TAX COLLECTION DISTRICT
610203	VENANGO	CLINTON TWP	FRANKLIN AREA S D	1	0.5	0.5	0	0	15	10	12000	1000	0	0	0	VENANGO TAX COLLECTION DISTRICT
610204	VENANGO	CLINTONVILLE BORO	FRANKLIN AREA S D	1	0.5	0.5	0	0	0	10	0	1000	0		0	VENANGO TAX COLLECTION DISTRICT
610205	VENANGO	FRANKLIN CITY	FRANKLIN AREA S D	1	1.25	0.5	0	0	47	5	12000	1000	0	0	0	VENANGO TAX COLLECTION DISTRICT
610206	VENANGO	FRENCHCREEK TWP	FRANKLIN AREA S D	1	0.5	0.5	0	0	5	5	0	1000	0	0	0	VENANGO TAX COLLECTION DISTRICT
610207	VENANGO	IRWIN TWP	FRANKLIN AREA S D	1	0.5	0.5	0	0	0	10	0	1000	0		0	VENANGO TAX COLLECTION DISTRICT
610208	VENANGO	MINERAL TWP	FRANKLIN AREA S D	1	0.5	0.5	0	0	0	10	0	1000	0		0	VENANGO TAX COLLECTION DISTRICT
610209	VENANGO	POLK BORO	FRANKLIN AREA S D	0	0.5	0.5	0	0	47	5	12000	1000	0	0	0	VENANGO TAX COLLECTION DISTRICT
610210	VENANGO	SANDYCREEK TWP	FRANKLIN AREA S D	1	0.5	0.5	0	0	5	5	0	1000	0	0	0	VENANGO TAX COLLECTION DISTRICT
610211	VENANGO	UTICA BORO	FRANKLIN AREA S D	1	0.5	0.5	0	0	0	10	0	1000	0		0	VENANGO TAX COLLECTION DISTRICT
610212	VENANGO	VICTORY TWP	FRANKLIN AREA S D	0	0.5	0.5	0	0	0	10	0	1000	0		0	VENANGO TAX COLLECTION DISTRICT
610301	VENANGO	CORNPLANTER TWP	OIL CITY AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	12	0	VENANGO TAX COLLECTION DISTRICT
610302	VENANGO	OAKLAND TWP	OIL CITY AREA S D	0	0.5	0.5	0	0	0	10	0	0	0		0	VENANGO TAX COLLECTION DISTRICT
610303	VENANGO	OIL CITY	OIL CITY AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	12	0	VENANGO TAX COLLECTION DISTRICT
610304	VENANGO	ROUSEVILLE BORO	OIL CITY AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	259	0	VENANGO TAX COLLECTION DISTRICT
610305	VENANGO	PRESIDENT TWP	OIL CITY AREA S D	0	0.5	0.5	0	0	0	10	0	0	0		0	VENANGO TAX COLLECTION DISTRICT
610401	VENANGO	COOPERSTOWN BORO	VALLEY GROVE S D	0	0.5	0.5	0	0	5	5	0	0	0	0	0	VENANGO TAX COLLECTION DISTRICT
610402	VENANGO	JACKSON TWP	VALLEY GROVE S D	1	0.5	0.5	0	0	0	10	0	0	0		0	VENANGO TAX COLLECTION DISTRICT
610403	VENANGO	SUGARCREEK BORO	VALLEY GROVE S D	1	0.5	0.5	0	0	42	10	12000	0	0	0	0	VENANGO TAX COLLECTION DISTRICT
620101	WARREN	BEAR LAKE BORO	WARREN COUNTY S D	0	0.5	0.5	0	0	0	5	0	1000	0		0	WARREN TAX COLLECTION DISTRICT
620102	WARREN	BROKENSTRAW TWP	WARREN COUNTY S D	1	0.5	0.5	0	0	47	5	12000	1000	0	0	0	WARREN TAX COLLECTION DISTRICT
620103	WARREN	CHERRY GROVE TWP	WARREN COUNTY S D	1	0.5	0.5	0	0	0	5	0	1000	0		0	WARREN TAX COLLECTION DISTRICT
620104	WARREN	CLARENDON BORO	WARREN COUNTY S D	1	0.5	0.5	0	0	47	5	12000	1000	0	0	0	WARREN TAX COLLECTION DISTRICT
620105	WARREN	CONEWANGO TWP	WARREN COUNTY S D	1	0.5	0.5	0	0	47	5	12000	1000	0	0	0	WARREN TAX COLLECTION DISTRICT
620106	WARREN	DEERFIELD TWP	WARREN COUNTY S D	0	0.5	0.5	0	0	0	5	0	1000	0		0	WARREN TAX COLLECTION DISTRICT
620107	WARREN	ELDRED TWP	WARREN COUNTY S D	1	0.5	0.5	0	0	0	5	0	1000	0		0	WARREN TAX COLLECTION DISTRICT
620108	WARREN	ELK TWP	WARREN COUNTY S D	1	0.5	0.5	0	0	0	5	0	1000	0		0	WARREN TAX COLLECTION DISTRICT
620109	WARREN	FARMINGTON TWP	WARREN COUNTY S D	0	0.5	0.5	0	0	0	5	0	1000	0		0	WARREN TAX COLLECTION DISTRICT
620110	WARREN	FREEHOLD TWP	WARREN COUNTY S D	0	0.5	0.5	0	0	0	5	0	1000	0		0	WARREN TAX COLLECTION DISTRICT
620111	WARREN	GLADE TWP	WARREN COUNTY S D	1	0.5	0.5	0	0	47	5	12000	1000	0	0	0	WARREN TAX COLLECTION DISTRICT
620112	WARREN	LIMESTONE TWP	WARREN COUNTY S D	0.5	0.5	0.5	0	0	0	5	0	1000	0		0	WARREN TAX COLLECTION DISTRICT
620113	WARREN	MEAD TWP	WARREN COUNTY S D	1	0.5	0.5	0	0	47	5	12000	1000	0	0	0	WARREN TAX COLLECTION DISTRICT
620114	WARREN	PINE GROVE TWP	WARREN COUNTY S D	1	0.5	0.5	0	0	0	5	0	1000	0		0	WARREN TAX COLLECTION DISTRICT
620115	WARREN	PITTSFIELD TWP	WARREN COUNTY S D	1	0.5	0.5	0	0	0	5	0	1000	0		0	WARREN TAX COLLECTION DISTRICT
620116	WARREN	PLEASANT TWP	WARREN COUNTY S D	1	0.5	0.5	0	0	47	5	12000	1000	0	0	0	WARREN TAX COLLECTION DISTRICT
620117	WARREN	SHEFFIELD TWP	WARREN COUNTY S D	1	0.5	0.5	0	0	47	5	12000	1000	0	0	0	WARREN TAX COLLECTION DISTRICT
620118	WARREN	SUGAR GROVE BORO	WARREN COUNTY S D	0	0.5	0.5	0	0	0	5	0	1000	0		0	WARREN TAX COLLECTION DISTRICT
620119	WARREN	SUGAR GROVE TWP	WARREN COUNTY S D	1	0.5	0.5	0	0	0	5	0	1000	0		0	WARREN TAX COLLECTION DISTRICT
620120	WARREN	TIDIOUTE BORO	WARREN COUNTY S D	0	0.5	0.5	0	0	47	5	12000	1000	0	0	0	WARREN TAX COLLECTION DISTRICT
620121	WARREN	TRIUMPH TWP	WARREN COUNTY S D	0	0.5	0.5	0	0	0	5	0	1000	0		0	WARREN TAX COLLECTION DISTRICT
620122	WARREN	WARREN CITY	WARREN COUNTY S D	1	2.3	0.5	0	0	47	5	12000	1000	0	0	0	WARREN TAX COLLECTION DISTRICT
620123	WARREN	WATSON TWP	WARREN COUNTY S D	0.5	0.5	0.5	0	0	0	5	0	1000	0		0	WARREN TAX COLLECTION DISTRICT
620124	WARREN	YOUNGSVILLE BORO	WARREN COUNTY S D	1	2	0.5	0	0	47	5	12000	1000	0	0	0	WARREN TAX COLLECTION DISTRICT
630101	WASHINGTON	CROSS CREEK TWP	AVELLA AREA S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		WASHINGTON TAX COLLECTION DISTRICT
630102	WASHINGTON	HOPEWELL TWP	AVELLA AREA S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		WASHINGTON TAX COLLECTION DISTRICT
630103	WASHINGTON	INDEPENDENCE TWP	AVELLA AREA S D	1	0.5	0.5	0	0	0	0	0	0	2			WASHINGTON TAX COLLECTION DISTRICT
630104	WASHINGTON	WEST MIDDLETOWN BORO	AVELLA AREA S D	1	0.5	0.5	0	0	0	0	0	0	2			WASHINGTON TAX COLLECTION DISTRICT
630201	WASHINGTON	BENTLEYVILLE BORO	BENTWORTH S D	0.5	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630202	WASHINGTON	COKEBURG BORO	BENTWORTH S D	0.5	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630203	WASHINGTON	ELLSWORTH BORO	BENTWORTH S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630204	WASHINGTON	NORTH BETHLEHEM TWP	BENTWORTH S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630205	WASHINGTON	SOMERSET TWP	BENTWORTH S D	1	0.5	0.5	0	0	5	5	0	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630301	WASHINGTON	BEALLSVILLE BORO	BETHLEHEM-CENTER S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630302	WASHINGTON	CENTERVILLE BORO	BETHLEHEM-CENTER S D	1	0.5	0.5	0	0	30	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630303	WASHINGTON	DEEMSTON BORO	BETHLEHEM-CENTER S D	0	0.5	0.5	0	0	47	5	12000	0	2	0	2	WASHINGTON TAX COLLECTION DISTRICT
630304	WASHINGTON	EAST BETHLEHEM TWP	BETHLEHEM-CENTER S D	1	0.5	0.5	0	0	5	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630305	WASHINGTON	MARIANNA BORO	BETHLEHEM-CENTER S D	1	0.5	0.5	0	0	10	5	0	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630306	WASHINGTON	WEST BETHLEHEM TWP	BETHLEHEM-CENTER S D	1	0.5	0.5	0	0	10	5	0	0	2	323	2	WASHINGTON TAX COLLECTION DISTRICT
630401	WASHINGTON	BURGETTSTOWN BORO	BURGETTSTOWN AREA S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		WASHINGTON TAX COLLECTION DISTRICT
630402	WASHINGTON	HANOVER TWP	BURGETTSTOWN AREA S D	1	0.5	0.5	0	0	0	0	0	0	2			WASHINGTON TAX COLLECTION DISTRICT
630403	WASHINGTON	JEFFERSON TWP	BURGETTSTOWN AREA S D	0.5	0.5	0.5	0	0	0	0	0	0	2			WASHINGTON TAX COLLECTION DISTRICT
630404	WASHINGTON	SMITH TWP	BURGETTSTOWN AREA S D	1	0.5	0.5	0	0	52	0	12000	0	2	274		WASHINGTON TAX COLLECTION DISTRICT
630501	WASHINGTON	ALLENPORT BORO	CALIFORNIA A S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630502	WASHINGTON	CALIFORNIA BORO	CALIFORNIA A S D	1	0.5	0.5	12000	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630503	WASHINGTON	COAL CENTER BORO	CALIFORNIA A S D	0.5	0.5	0.5	0	0	0	5	0	0	2		2	WASHINGTON TAX COLLECTION DISTRICT
630504	WASHINGTON	ELCO BORO	CALIFORNIA A S D	1	0.5	0.5	0	0	0	5	0	0	2		2	WASHINGTON TAX COLLECTION DISTRICT
630505	WASHINGTON	LONG BRANCH BORO	CALIFORNIA A S D	1	0.5	0.5	0	0	5	5	0	0	2	166	2	WASHINGTON TAX COLLECTION DISTRICT
630506	WASHINGTON	ROSCOE BORO	CALIFORNIA A S D	1	0.5	0.5	0	0	5	5	0	0	2	258	2	WASHINGTON TAX COLLECTION DISTRICT
630507	WASHINGTON	WEST BROWNSVILLE BORO	CALIFORNIA A S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630508	WASHINGTON	WEST PIKE RUN TWP	CALIFORNIA A S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630601	WASHINGTON	CANONSBURG BORO	CANON-MCMILLAN S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630602	WASHINGTON	CECIL TWP	CANON-MCMILLAN S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630603	WASHINGTON	NORTH STRABANE TWP	CANON-MCMILLAN S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630701	WASHINGTON	CHARLEROI BORO	CHARLEROI AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630702	WASHINGTON	DUNLEVY BORO	CHARLEROI AREA S D	1	0.5	0.5	0	0	25	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630703	WASHINGTON	FALLOWFIELD TWP	CHARLEROI AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630704	WASHINGTON	NORTH CHARLEROI BORO	CHARLEROI AREA S D	1	0.5	0.5	0	0	5	5	0	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630705	WASHINGTON	SPEERS BORO	CHARLEROI AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	283	2	WASHINGTON TAX COLLECTION DISTRICT
630706	WASHINGTON	STOCKDALE BORO	CHARLEROI AREA S D	1	0.5	0.5	0	0	0	5	0	0	2		2	WASHINGTON TAX COLLECTION DISTRICT
630707	WASHINGTON	TWILIGHT BORO	CHARLEROI AREA S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630801	WASHINGTON	CHARTIERS TWP	CHARTIERS-HOUSTON S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630802	WASHINGTON	HOUSTON BORO	CHARTIERS-HOUSTON S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
630901	ALLEGHENY / WASHINGTON	MCDONALD BORO	FORT CHERRY S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		WASHINGTON TAX COLLECTION DISTRICT
630902	WASHINGTON	MIDWAY BORO	FORT CHERRY S D	0	0.5	0.5	0	0	0	0	0	0	2			WASHINGTON TAX COLLECTION DISTRICT
630903	WASHINGTON	MT PLEASANT TWP	FORT CHERRY S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		WASHINGTON TAX COLLECTION DISTRICT
630904	WASHINGTON	ROBINSON TWP	FORT CHERRY S D	1	0.5	0.5	0	0	52	0	12000	0	2	255		WASHINGTON TAX COLLECTION DISTRICT
631001	WASHINGTON	BLAINE TWP	MCGUFFEY S D	1	0.5	0.5	0	0	10	0	0	0	2	2		WASHINGTON TAX COLLECTION DISTRICT
631002	WASHINGTON	BUFFALO TWP	MCGUFFEY S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		WASHINGTON TAX COLLECTION DISTRICT
631003	WASHINGTON	CLAYSVILLE BORO	MCGUFFEY S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		WASHINGTON TAX COLLECTION DISTRICT
631004	WASHINGTON	DONEGAL TWP	MCGUFFEY S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		WASHINGTON TAX COLLECTION DISTRICT
631005	WASHINGTON	EAST FINLEY TWP	MCGUFFEY S D	1	0.5	0.5	0	0	0	0	0	0	2			WASHINGTON TAX COLLECTION DISTRICT
631006	WASHINGTON	GREEN HILLS BORO	MCGUFFEY S D	0	0.5	0.5	0	0	0	0	0	0	2			WASHINGTON TAX COLLECTION DISTRICT
631007	WASHINGTON	MORRIS TWP	MCGUFFEY S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		WASHINGTON TAX COLLECTION DISTRICT
631008	WASHINGTON	SOUTH FRANKLIN TWP	MCGUFFEY S D	1	0.5	0.5	0	0	47	0	12000	0	2	278		WASHINGTON TAX COLLECTION DISTRICT
631010	WASHINGTON	WEST FINLEY TWP	MCGUFFEY S D	1	0.5	0.5	0	0	0	0	0	0	2			WASHINGTON TAX COLLECTION DISTRICT
631101	WASHINGTON	PETERS TWP	PETERS TOWNSHIP S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
631201	WASHINGTON	CARROLL TWP	RINGGOLD S D	0.5	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
631202	WASHINGTON	DONORA BORO	RINGGOLD S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
631203	WASHINGTON	FINLEYVILLE BORO	RINGGOLD S D	1	0.5	0.5	0	0	5	5	0	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
631204	WASHINGTON	MONONGAHELA CITY	RINGGOLD S D	1	0.5	0.5	0	0	5	5	0	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
631205	WASHINGTON	NEW EAGLE BORO	RINGGOLD S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
631206	WASHINGTON	NOTTINGHAM TWP	RINGGOLD S D	1	0.5	0.5	3200	0	5	5	0	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
631207	WASHINGTON	UNION TWP	RINGGOLD S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
631301	WASHINGTON	AMWELL TWP	TRINITY AREA S D	1	0.5	0.5	0	0	47	5	12000	1000	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
631302	WASHINGTON	CANTON TWP	TRINITY AREA S D	1	0.5	0.5	0	0	47	5	12000	1000	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
631303	WASHINGTON	NORTH FRANKLIN TWP	TRINITY AREA S D	0	0.5	0.5	0	0	47	5	12000	1000	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
631304	WASHINGTON	SOUTH STRABANE TWP	TRINITY AREA S D	1	0.5	0.5	200	0	47	5	12000	1000	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
631401	WASHINGTON	EAST WASHINGTON BORO	WASHINGTON S D	0.5	0.5	0.5	0	0	47	5	12000	12000	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
631402	WASHINGTON	WASHINGTON CITY	WASHINGTON S D	1	0.5	0.5	0	0	47	5	12000	12000	2	2	2	WASHINGTON TAX COLLECTION DISTRICT
640101	WAYNE	BERLIN TWP	WAYNE HIGHLANDS S D	0	0	0	0	0	0	0	0	0	0			WAYNE TAX COLLECTION DISTRICT
640102	WAYNE	BETHANY BORO	WAYNE HIGHLANDS S D	0	0	0	0	0	0	0	0	0	0			WAYNE TAX COLLECTION DISTRICT
640103	WAYNE	BUCKINGHAM TWP	WAYNE HIGHLANDS S D	0	0	0	0	0	0	0	0	0	0			WAYNE TAX COLLECTION DISTRICT
640104	WAYNE	CHERRY RIDGE TWP	WAYNE HIGHLANDS S D	0	0	0	0	0	0	0	0	0	0			WAYNE TAX COLLECTION DISTRICT
640105	WAYNE	DAMASCUS TWP	WAYNE HIGHLANDS S D	0	0	0	0	0	0	0	0	0	0			WAYNE TAX COLLECTION DISTRICT
640106	WAYNE	DYBERRY TWP	WAYNE HIGHLANDS S D	0	0	0	0	0	0	0	0	0	0			WAYNE TAX COLLECTION DISTRICT
640107	WAYNE	HONESDALE BORO	WAYNE HIGHLANDS S D	0	0	0	0	0	52	0	12000	0	0	138		WAYNE TAX COLLECTION DISTRICT
640108	WAYNE	LEBANON TWP	WAYNE HIGHLANDS S D	0	0	0	0	0	0	0	0	0	0			WAYNE TAX COLLECTION DISTRICT
640109	WAYNE	MANCHESTER TWP	WAYNE HIGHLANDS S D	0	0	0	0	0	0	0	0	0	0			WAYNE TAX COLLECTION DISTRICT
640110	WAYNE	OREGON TWP	WAYNE HIGHLANDS S D	0	0	0	0	0	0	0	0	0	0			WAYNE TAX COLLECTION DISTRICT
640111	WAYNE	PRESTON TWP	WAYNE HIGHLANDS S D	0	0	0	0	0	0	0	0	0	0			WAYNE TAX COLLECTION DISTRICT
640112	WAYNE	PROMPTON BORO	WAYNE HIGHLANDS S D	0	0	0	0	0	0	0	0	0	0			WAYNE TAX COLLECTION DISTRICT
640113	WAYNE	SCOTT TWP	WAYNE HIGHLANDS S D	0	0	0	0	0	0	0	0	0	0			WAYNE TAX COLLECTION DISTRICT
640114	WAYNE	TEXAS TWP	WAYNE HIGHLANDS S D	0	0	0	0	0	10	0	0	0	0	290		WAYNE TAX COLLECTION DISTRICT
640201	WAYNE	CANAAN TWP	WESTERN WAYNE S D	1	1	0	0	0	0	0	0	0	0			WAYNE TAX COLLECTION DISTRICT
640202	WAYNE	CLINTON TWP	WESTERN WAYNE S D	0.5	0.5	0	0	0	0	0	0	0	0			WAYNE TAX COLLECTION DISTRICT
640203	WAYNE	LAKE TWP	WESTERN WAYNE S D	0.5	0.5	0	0	0	0	0	0	0	0			WAYNE TAX COLLECTION DISTRICT
640204	WAYNE	SALEM TWP	WESTERN WAYNE S D	0.5	0.5	0	0	0	0	0	0	0	0			WAYNE TAX COLLECTION DISTRICT
640205	WAYNE	SOUTH CANAAN TWP	WESTERN WAYNE S D	0.5	0.5	0	0	0	10	0	0	0	0	275		WAYNE TAX COLLECTION DISTRICT
640206	WAYNE	STERLING TWP	WESTERN WAYNE S D	1	1	0	0	0	0	0	0	0	0			WAYNE TAX COLLECTION DISTRICT
640207	WAYNE	WAYMART BORO	WESTERN WAYNE S D	0	0	0	0	0	52	0	12000	0	0	319		WAYNE TAX COLLECTION DISTRICT
650101	FAYETTE	BELLE VERNON BORO	BELLE VERNON AREA S D	1	0.5	0.5	0	0	5	5	0	12000	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
650102	FAYETTE	FAYETTE CITY BORO	BELLE VERNON AREA S D	0	0.5	0.5	0	0	5	5	0	12000	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
650103	FAYETTE	WASHINGTON TWP	BELLE VERNON AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
650104	WESTMORELAND	NORTH BELLE VERNON BORO	BELLE VERNON AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
650105	WESTMORELAND	ROSTRAVER TWP	BELLE VERNON AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
650201	WESTMORELAND	LOWER BURRELL CITY	BURRELL S D	0	0.5	0.5	0	0	47	5	12000	0	0	169	169	WESTMORELAND TAX COLLECTION DISTRICT
650202	WESTMORELAND	UPPER BURRELL TWP	BURRELL S D	1	0.5	0.5	0	0	47	5	12000	0	0	303	304	WESTMORELAND TAX COLLECTION DISTRICT
650301	WESTMORELAND	DERRY BORO	DERRY AREA S D	1	0.5	0.5	0	0	0	10	0	0	0		0	WESTMORELAND TAX COLLECTION DISTRICT
650302	WESTMORELAND	DERRY TWP	DERRY AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	79	0	WESTMORELAND TAX COLLECTION DISTRICT
650303	WESTMORELAND	NEW ALEXANDRIA BORO	DERRY AREA S D	0	0.5	0.5	0	0	42	10	12000	0	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
650401	WESTMORELAND	DELMONT BORO	FRANKLIN REGIONAL S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
650402	WESTMORELAND	EXPORT BORO	FRANKLIN REGIONAL S D	0	0.5	0.5	0	0	5	5	0	12000	0	101	102	WESTMORELAND TAX COLLECTION DISTRICT
650403	WESTMORELAND	MURRYSVILLE BORO	FRANKLIN REGIONAL S D	0	0.7	0.5	0	0	47	5	12000	12000	0	2	2	WESTMORELAND TAX COLLECTION DISTRICT
650501	WESTMORELAND	LATROBE BORO	GREATER LATROBE S D	1	0.9	0.5	0	0	47	5	12000	0	0	154	155	WESTMORELAND TAX COLLECTION DISTRICT
650502	WESTMORELAND	UNITY TWP	GREATER LATROBE S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	300	301	WESTMORELAND TAX COLLECTION DISTRICT
650503	WESTMORELAND	YOUNGSTOWN BORO	GREATER LATROBE S D	0	0.5	0.5	0	0	47	5	12000	0	0	338	339	WESTMORELAND TAX COLLECTION DISTRICT
650601	WESTMORELAND	DELMONT BORO	GREENSBURG SALEM S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		WESTMORELAND TAX COLLECTION DISTRICT
650602	WESTMORELAND	GREENSBURG CITY	GREENSBURG SALEM S D	0	1.15	0.5	0	0	52	0	12000	0	0	2		WESTMORELAND TAX COLLECTION DISTRICT
650603	WESTMORELAND	SALEM TWP	GREENSBURG SALEM S D	1	0.5	0.5	0	0	52	0	12000	0	0	262		WESTMORELAND TAX COLLECTION DISTRICT
650604	WESTMORELAND	SOUTH GREENSBURG BORO	GREENSBURG SALEM S D	0.5	0.5	0.5	0	0	52	0	12000	0	0	2		WESTMORELAND TAX COLLECTION DISTRICT
650605	WESTMORELAND	SOUTHWEST GREENSBURG BORO	GREENSBURG SALEM S D	0	0.5	0.5	0	0	52	0	12000	0	0	281		WESTMORELAND TAX COLLECTION DISTRICT
650701	WESTMORELAND	ADAMSBURG BORO	HEMPFIELD AREA S D	0.5	0.5	0.5	0	0	47	5	12000	3200	0	2	2	WESTMORELAND TAX COLLECTION DISTRICT
650702	WESTMORELAND	GREENSBURG CITY	HEMPFIELD AREA S D	0	1.15	0.5	0	0	47	5	12000	3200	0	2	2	WESTMORELAND TAX COLLECTION DISTRICT
650703	WESTMORELAND	HEMPFIELD TWP	HEMPFIELD AREA S D	0.5	0.5	0.5	0	0	47	5	12000	3200	0	2	2	WESTMORELAND TAX COLLECTION DISTRICT
650704	WESTMORELAND	HUNKER BORO	HEMPFIELD AREA S D	0.5	0.5	0.5	0	0	0	5	0	3200	0		2	WESTMORELAND TAX COLLECTION DISTRICT
650705	WESTMORELAND	MANOR BORO	HEMPFIELD AREA S D	0.5	0.5	0.5	0	0	47	5	12000	3200	0	183	0	WESTMORELAND TAX COLLECTION DISTRICT
650706	WESTMORELAND	NEW STANTON BORO	HEMPFIELD AREA S D	0.5	0.5	0.5	0	0	47	5	12000	3200	0	2	2	WESTMORELAND TAX COLLECTION DISTRICT
650707	WESTMORELAND	YOUNGWOOD BORO	HEMPFIELD AREA S D	1	0.5	0.5	0	0	47	5	12000	3200	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
650708	WESTMORELAND	SOUTH GREENSBURG BORO	HEMPFIELD AREA S D	0.5	0.5	0.5	0	0	47	5	12000	3200	0	2	2	WESTMORELAND TAX COLLECTION DISTRICT
650709	WESTMORELAND	JEANNETTE CITY	HEMPFIELD AREA S D	1	0.9	0.5	0	0	47	5	12000	3200	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
650801	WESTMORELAND	JEANNETTE CITY	JEANNETTE CITY S D	1	0.9	0.5	0	0	52	0	12000	0	0	0		WESTMORELAND TAX COLLECTION DISTRICT
650901	ARMSTRONG	PARKS TWP	KISKI AREA S D	0	0.5	0.5	0	0	52	0	12000	0	0	228		WESTMORELAND TAX COLLECTION DISTRICT
650902	WESTMORELAND	ALLEGHENY TWP	KISKI AREA S D	0	0.5	0.5	0	0	52	0	12000	0	0	0		WESTMORELAND TAX COLLECTION DISTRICT
650903	WESTMORELAND	AVONMORE BORO	KISKI AREA S D	0	0.5	0.5	0	0	52	0	12000	0	0	0		WESTMORELAND TAX COLLECTION DISTRICT
650904	WESTMORELAND	BELL TWP	KISKI AREA S D	0	0.5	0.5	0	0	52	0	12000	0	0	0		WESTMORELAND TAX COLLECTION DISTRICT
650905	WESTMORELAND	EAST VANDERGRIFT BORO	KISKI AREA S D	1	0.5	0.5	0	0	0	0	0	0	0			WESTMORELAND TAX COLLECTION DISTRICT
650906	WESTMORELAND	HYDE PARK BORO	KISKI AREA S D	0.5	0.5	0.5	0	0	52	0	12000	0	0	140		WESTMORELAND TAX COLLECTION DISTRICT
650907	WESTMORELAND	OKLAHOMA BORO	KISKI AREA S D	0	0.5	0.5	0	0	0	0	0	0	0			WESTMORELAND TAX COLLECTION DISTRICT
650908	WESTMORELAND	VANDERGRIFT BORO	KISKI AREA S D	0	0.5	0.5	0	0	52	0	12000	0	0	310		WESTMORELAND TAX COLLECTION DISTRICT
650909	WESTMORELAND	WASHINGTON TWP	KISKI AREA S D	0	0.5	0.5	0	0	52	0	12000	0	0	0		WESTMORELAND TAX COLLECTION DISTRICT
651001	WESTMORELAND	BOLIVAR BORO	LIGONIER VALLEY S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
651002	WESTMORELAND	COOK TWP	LIGONIER VALLEY S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
651003	WESTMORELAND	FAIRFIELD TWP	LIGONIER VALLEY S D	1	0.5	0.5	0	0	5	5	0	0	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
651004	WESTMORELAND	LAUREL MOUNTAIN BORO	LIGONIER VALLEY S D	1	0.5	0.5	0	0	0	5	0	0	0		0	WESTMORELAND TAX COLLECTION DISTRICT
651005	WESTMORELAND	LIGONIER BORO	LIGONIER VALLEY S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
651006	WESTMORELAND	LIGONIER TWP	LIGONIER VALLEY S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
651007	WESTMORELAND	NEW FLORENCE BORO	LIGONIER VALLEY S D	0	0.5	0.5	0	0	5	5	0	0	0	209	0	WESTMORELAND TAX COLLECTION DISTRICT
651008	WESTMORELAND	SEWARD BORO	LIGONIER VALLEY S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
651009	WESTMORELAND	ST CLAIR TWP	LIGONIER VALLEY S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
651101	WESTMORELAND	MONESSEN CITY	MONESSEN CITY S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
651201	WESTMORELAND	DONEGAL BORO	MT PLEASANT AREA S D	0.5	0.5	0.5	0	0	0	5	0	0	0		0	WESTMORELAND TAX COLLECTION DISTRICT
651202	WESTMORELAND	DONEGAL TWP	MT PLEASANT AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
651203	WESTMORELAND	MT PLEASANT BORO	MT PLEASANT AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
651204	WESTMORELAND	MT PLEASANT TWP	MT PLEASANT AREA S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
651301	WESTMORELAND	ARNOLD CITY	NEW KENSNGTN-ARNLD S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	17	WESTMORELAND TAX COLLECTION DISTRICT
651302	WESTMORELAND	NEW KENSINGTON CITY	NEW KENSNGTN-ARNLD S D	0	0.5	0.5	0	0	47	5	12000	0	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
651401	WESTMORELAND	IRWIN BORO	NORWIN S D	0.5	0.5	0.5	0	0	47	5	12000	12000	0	2	2	WESTMORELAND TAX COLLECTION DISTRICT
651402	WESTMORELAND	NORTH HUNTINGDON TWP	NORWIN S D	1	0.5	0.5	0	0	47	5	12000	12000	0	2	2	WESTMORELAND TAX COLLECTION DISTRICT
651403	WESTMORELAND	NORTH IRWIN BORO	NORWIN S D	0	0.5	0.5	0	0	0	10	0	12000	0		0	WESTMORELAND TAX COLLECTION DISTRICT
651404	ALLEGHENY	SOUTH VERSAILLES TWP	NORWIN S D	0.5	0.5	0.5	0	0	0	10	0	12000	0		0	WESTMORELAND TAX COLLECTION DISTRICT
651405	ALLEGHENY	WHITE OAK BORO	NORWIN S D	1	0.5	0.5	0	0	47	5	12000	12000	0	2	2	WESTMORELAND TAX COLLECTION DISTRICT
651501	WESTMORELAND	MANOR BORO	PENN-TRAFFORD S D	0.5	0.5	0.5	0	0	47	5	12000	12000	0	183	184	WESTMORELAND TAX COLLECTION DISTRICT
651502	WESTMORELAND	PENN BORO	PENN-TRAFFORD S D	1	0.5	0.5	0	0	47	5	12000	12000	0	229	230	WESTMORELAND TAX COLLECTION DISTRICT
651503	WESTMORELAND	PENN TWP	PENN-TRAFFORD S D	0.5	0.5	0.5	0	0	47	5	12000	12000	0	231	232	WESTMORELAND TAX COLLECTION DISTRICT
651504	ALLEGHENY / WESTMORELAND	TRAFFORD BORO	PENN-TRAFFORD S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
651505	WESTMORELAND	JEANNETTE CITY	PENN-TRAFFORD S D	1	0.9	0.5	0	0	47	5	12000	12000	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
651601	FAYETTE	EVERSON BORO	SOUTHMORELAND S D	0	0.5	0.5	0	0	5	5	0	0	0	100	100	WESTMORELAND TAX COLLECTION DISTRICT
651602	FAYETTE	UPPER TYRONE TWP	SOUTHMORELAND S D	1	0.5	0.5	0	0	5	5	0	0	0	308	308	WESTMORELAND TAX COLLECTION DISTRICT
651603	WESTMORELAND	EAST HUNTINGDON TWP	SOUTHMORELAND S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	87	88	WESTMORELAND TAX COLLECTION DISTRICT
651604	WESTMORELAND	SCOTTDALE BORO	SOUTHMORELAND S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	265	265	WESTMORELAND TAX COLLECTION DISTRICT
651701	WESTMORELAND	ARONA BORO	YOUGH S D	0	0.5	0.5	0	0	0	10	0	0	0		0	WESTMORELAND TAX COLLECTION DISTRICT
651702	WESTMORELAND	MADISON BORO	YOUGH S D	0	0.5	0.5	0	0	0	10	0	0	0		0	WESTMORELAND TAX COLLECTION DISTRICT
651703	WESTMORELAND	SEWICKLEY TWP	YOUGH S D	1	0.5	0.5	0	0	47	5	12000	0	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
651704	WESTMORELAND	SMITHTON BORO	YOUGH S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
651705	WESTMORELAND	SOUTH HUNTINGDON TWP	YOUGH S D	0.5	0.5	0.5	0	0	5	5	0	0	0	2	2	WESTMORELAND TAX COLLECTION DISTRICT
651706	WESTMORELAND	SUTERSVILLE BORO	YOUGH S D	0.5	0.5	0.5	0	0	5	5	0	0	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
651707	WESTMORELAND	WEST NEWTON BORO	YOUGH S D	0.5	0.5	0.5	0	0	47	5	12000	0	0	0	0	WESTMORELAND TAX COLLECTION DISTRICT
660101	LACKAWANNA	BENTON TWP	LACKAWANNA TRAIL S D	0	0.5	0.5	0	0	0	0	0	0	0			WYOMING TAX COLLECTION DISTRICT
660102	LACKAWANNA	DALTON BORO	LACKAWANNA TRAIL S D	1	0.5	0.5	0	0	52	0	12000	0	0	0		WYOMING TAX COLLECTION DISTRICT
660103	LACKAWANNA	LAPLUME TWP	LACKAWANNA TRAIL S D	0	0.5	0.5	0	0	0	0	0	0	0			WYOMING TAX COLLECTION DISTRICT
660104	LACKAWANNA	WEST ABINGTON TWP	LACKAWANNA TRAIL S D	0	0.5	0.5	0	0	0	0	0	0	0			WYOMING TAX COLLECTION DISTRICT
660105	WYOMING	CLINTON TWP	LACKAWANNA TRAIL S D	0	0.5	0.5	0	0	52	0	12000	0	0	0		WYOMING TAX COLLECTION DISTRICT
660106	WYOMING	FACTORYVILLE BORO	LACKAWANNA TRAIL S D	0	0.5	0.5	0	0	52	0	12000	0	0	0		WYOMING TAX COLLECTION DISTRICT
660107	WYOMING	NICHOLSON BORO	LACKAWANNA TRAIL S D	1	0.5	0.5	0	0	0	0	0	0	0			WYOMING TAX COLLECTION DISTRICT
660108	WYOMING	NICHOLSON TWP	LACKAWANNA TRAIL S D	1	0.5	0.5	0	0	0	0	0	0	0			WYOMING TAX COLLECTION DISTRICT
660201	WYOMING	EATON TWP	TUNKHANNOCK AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	WYOMING TAX COLLECTION DISTRICT
660202	WYOMING	FALLS TWP	TUNKHANNOCK AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	WYOMING TAX COLLECTION DISTRICT
660203	WYOMING	FORKSTON TWP	TUNKHANNOCK AREA S D	1	0.5	0.5	0	0	0	10	0	12000	0		0	WYOMING TAX COLLECTION DISTRICT
660204	WYOMING	LEMON TWP	TUNKHANNOCK AREA S D	0	0.5	0.5	0	0	5	5	0	12000	0	158	0	WYOMING TAX COLLECTION DISTRICT
660205	WYOMING	MEHOOPANY TWP	TUNKHANNOCK AREA S D	1	0.5	0.5	0	0	5	5	0	12000	0	0	0	WYOMING TAX COLLECTION DISTRICT
660206	WYOMING	MONROE TWP	TUNKHANNOCK AREA S D	0	0.5	0.5	0	0	5	5	0	12000	0	0	0	WYOMING TAX COLLECTION DISTRICT
660207	WYOMING	NORTH BRANCH TWP	TUNKHANNOCK AREA S D	0.5	0.5	0.5	0	0	0	10	0	12000	0		0	WYOMING TAX COLLECTION DISTRICT
660208	WYOMING	NORTHMORELAND TWP	TUNKHANNOCK AREA S D	0	0.5	0.5	0	0	5	5	0	12000	0	0	0	WYOMING TAX COLLECTION DISTRICT
660209	WYOMING	OVERFIELD TWP	TUNKHANNOCK AREA S D	1	0.5	0.5	0	0	42	10	12000	12000	0	0	0	WYOMING TAX COLLECTION DISTRICT
660210	WYOMING	TUNKHANNOCK BORO	TUNKHANNOCK AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	WYOMING TAX COLLECTION DISTRICT
660211	WYOMING	TUNKHANNOCK TWP	TUNKHANNOCK AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	WYOMING TAX COLLECTION DISTRICT
660212	WYOMING	WASHINGTON TWP	TUNKHANNOCK AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	0	0	0	WYOMING TAX COLLECTION DISTRICT
660213	WYOMING	WINDHAM TWP	TUNKHANNOCK AREA S D	1	0.5	0.5	0	0	5	5	0	12000	0	0	0	WYOMING TAX COLLECTION DISTRICT
670101	YORK	MANCHESTER TWP	CENTRAL YORK S D	1	0.5	0.5	0	0	52	0	12000	0	1	83		YORK TAX COLLECTION DISTRICT
670102	YORK	NORTH YORK BORO	CENTRAL YORK S D	0.5	0.5	0.5	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
670103	YORK	SPRINGETTSBURY TWP	CENTRAL YORK S D	1	0.5	0.5	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
670201	YORK	DALLASTOWN BORO	DALLASTOWN AREA S D	1	0.5	0.5	0	0	10	0	0	0	1	1		YORK TAX COLLECTION DISTRICT
670202	YORK	JACOBUS BORO	DALLASTOWN AREA S D	1	0.5	0.5	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
670203	YORK	LOGANVILLE BORO	DALLASTOWN AREA S D	1	0.5	0.5	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
670204	YORK	SPRINGFIELD TWP	DALLASTOWN AREA S D	1	0.5	0.5	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
670205	YORK	YOE BORO	DALLASTOWN AREA S D	1	0.5	0.5	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
670206	YORK	YORK TWP	DALLASTOWN AREA S D	1	0.5	0.5	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
670301	YORK	DOVER BORO	DOVER AREA S D	1	0.5	0.9	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
670302	YORK	DOVER TWP	DOVER AREA S D	1	0.5	0.9	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
670401	YORK	EAST PROSPECT BORO	EASTERN YORK S D	1	0.5	0.5	0	0	0	10	0	0	1		1	YORK TAX COLLECTION DISTRICT
670402	YORK	HALLAM BORO	EASTERN YORK S D	1	0.5	0.5	0	0	0	10	0	0	1		1	YORK TAX COLLECTION DISTRICT
670403	YORK	HELLAM TWP	EASTERN YORK S D	1	0.5	0.5	0	0	42	10	12000	0	1	1	1	YORK TAX COLLECTION DISTRICT
670404	YORK	LOWER WINDSOR TWP	EASTERN YORK S D	1	0.5	0.5	0	0	0	10	0	0	1		1	YORK TAX COLLECTION DISTRICT
670405	YORK	WRIGHTSVILLE BORO	EASTERN YORK S D	1	0.5	0.5	0	0	42	10	12000	0	1	1	1	YORK TAX COLLECTION DISTRICT
670406	YORK	YORKANA BORO	EASTERN YORK S D	0	0.5	0.5	0	0	0	10	0	0	1		1	YORK TAX COLLECTION DISTRICT
670501	YORK	HANOVER BORO	HANOVER PUBLIC S D	1	0.5	0.5	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
670601	YORK	CONEWAGO TWP	NORTHEASTERN YORK CO SD	1	0.5	0.5	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
670602	YORK	EAST MANCHESTER TWP	NORTHEASTERN YORK CO SD	1	0.5	0.5	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
670603	YORK	MANCHESTER BORO	NORTHEASTERN YORK CO SD	1	0.5	0.5	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
670604	YORK	MT WOLF BORO	NORTHEASTERN YORK CO SD	1	0.5	0.5	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
670605	YORK	NEWBERRY TWP	NORTHEASTERN YORK CO SD	1	0.5	0.5	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
670606	YORK	YORK HAVEN BORO	NORTHEASTERN YORK CO SD	1	0.5	0.5	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
670701	YORK	CARROLL TWP	NORTHERN YORK CO S D	1	0.5	0.75	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
670702	YORK	DILLSBURG BORO	NORTHERN YORK CO S D	1	0.5	0.75	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
670703	YORK	FRANKLIN TWP	NORTHERN YORK CO S D	1	0.5	0.75	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
670704	YORK	FRANKLINTOWN BORO	NORTHERN YORK CO S D	0.5	0.5	0.75	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
670705	YORK	MONAGHAN TWP	NORTHERN YORK CO S D	1	0.5	0.75	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
670706	YORK	WARRINGTON TWP	NORTHERN YORK CO S D	1	0.5	0.75	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
670707	YORK	WELLSVILLE BORO	NORTHERN YORK CO S D	1	0.5	0.75	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
670708	YORK	WASHINGTON TWP	NORTHERN YORK CO S D	1	0.5	0.75	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
670801	YORK	CHANCEFORD TWP	RED LION AREA S D	1	0.5	0.5	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
670802	YORK	FELTON BORO	RED LION AREA S D	1	0.5	0.5	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
670803	YORK	LOWER CHANCEFORD TWP	RED LION AREA S D	1	0.5	0.5	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
670804	YORK	NORTH HOPEWELL TWP	RED LION AREA S D	1	0.5	0.5	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
670805	YORK	RED LION BORO	RED LION AREA S D	1	0.5	0.5	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
670806	YORK	WINDSOR BORO	RED LION AREA S D	1	0.5	0.5	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
670807	YORK	WINDSOR TWP	RED LION AREA S D	1	0.5	0.5	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
670808	YORK	WINTERSTOWN BORO	RED LION AREA S D	1	0.5	0.5	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
670901	YORK	CROSS ROADS BORO	SOUTH EASTERN S D	1	0.5	0.5	0	0	0	10	0	12000	1		1	YORK TAX COLLECTION DISTRICT
670902	YORK	DELTA BORO	SOUTH EASTERN S D	1	0.5	0.5	0	0	0	10	0	12000	1		1	YORK TAX COLLECTION DISTRICT
670903	YORK	EAST HOPEWELL TWP	SOUTH EASTERN S D	0.5	0.5	0.5	0	0	0	10	0	12000	1		1	YORK TAX COLLECTION DISTRICT
670904	YORK	FAWN GROVE BORO	SOUTH EASTERN S D	1	0.5	0.5	0	0	42	10	12000	12000	1	1	1	YORK TAX COLLECTION DISTRICT
670905	YORK	FAWN TWP	SOUTH EASTERN S D	1	0.5	0.5	0	0	42	10	12000	12000	1	1	1	YORK TAX COLLECTION DISTRICT
670906	YORK	HOPEWELL TWP	SOUTH EASTERN S D	1	0.5	0.5	0	0	42	10	12000	12000	1	1	1	YORK TAX COLLECTION DISTRICT
670907	YORK	PEACH BOTTOM TWP	SOUTH EASTERN S D	1	0.5	0.5	0	0	42	10	12000	12000	1	1	1	YORK TAX COLLECTION DISTRICT
670908	YORK	STEWARTSTOWN BORO	SOUTH EASTERN S D	1	0.5	0.5	0	0	0	10	0	12000	1		1	YORK TAX COLLECTION DISTRICT
671001	YORK	MANHEIM TWP	SOUTH WESTERN S D	1	0.5	0.5	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
671002	YORK	PENN TWP	SOUTH WESTERN S D	1	0.5	0.5	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
671003	YORK	WEST MANHEIM TWP	SOUTH WESTERN S D	1	0.5	0.5	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
671101	YORK	CODORUS TWP	SOUTHERN YORK CO S D	1	0.5	0.8	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
671102	YORK	GLEN ROCK BORO	SOUTHERN YORK CO S D	1	0.5	0.8	0	0	20	0	12000	0	1	124		YORK TAX COLLECTION DISTRICT
671103	YORK	NEW FREEDOM BORO	SOUTHERN YORK CO S D	1	0.5	0.8	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
671104	YORK	RAILROAD BORO	SOUTHERN YORK CO S D	1	0.5	0.8	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
671105	YORK	SHREWSBURY BORO	SOUTHERN YORK CO S D	1	0.5	0.8	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
671106	YORK	SHREWSBURY TWP	SOUTHERN YORK CO S D	1	0.5	0.8	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
671201	YORK	HEIDELBERG TWP	SPRING GROVE AREA S D	0	0.5	0.5	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
671202	YORK	JACKSON TWP	SPRING GROVE AREA S D	1	0.5	0.5	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
671203	YORK	JEFFERSON BORO	SPRING GROVE AREA S D	1	0.5	0.5	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
671204	YORK	NEW SALEM BORO	SPRING GROVE AREA S D	1	0.5	0.5	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
671205	YORK	NORTH CODORUS TWP	SPRING GROVE AREA S D	1	0.5	0.5	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
671206	YORK	PARADISE TWP	SPRING GROVE AREA S D	1	0.5	0.5	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
671207	YORK	SEVEN VALLEYS BORO	SPRING GROVE AREA S D	1	0.5	0.5	0	0	0	0	0	0	1			YORK TAX COLLECTION DISTRICT
671208	YORK	SPRING GROVE BORO	SPRING GROVE AREA S D	1	0.5	0.5	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
671301	YORK	WEST MANCHESTER TWP	WEST YORK AREA S D	1	0.5	0.5	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
671302	YORK	WEST YORK BORO	WEST YORK AREA S D	1	0.5	0.5	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
671401	YORK	YORK CITY	YORK CITY S D	1.25	0.75	0.5	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
671501	YORK	SPRING GARDEN TWP	YORK SUBURBAN S D	1	0.5	0.5	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
671502	YORK	SPRINGETTSBURY TWP	YORK SUBURBAN S D	1	0.5	0.5	0	0	52	0	12000	0	1	1		YORK TAX COLLECTION DISTRICT
700101	ALLEGHENY	MOUNT OLIVER BORO	PITTSBURGH S D	0	1	2	0	0	52	0	12000	0	24	24		ALLEGHENY CENTRAL TAX COLLECTION DISTRICT
700102	ALLEGHENY	PITTSBURGH CITY	PITTSBURGH S D	1	1	2	0	0	52	0	12000	0	24	242		ALLEGHENY CENTRAL TAX COLLECTION DISTRICT
710101	ALLEGHENY	CHESWICK BORO	ALLEGHENY VALLEY S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710102	ALLEGHENY	HARMAR TWP	ALLEGHENY VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710103	ALLEGHENY	SPRINGDALE BORO	ALLEGHENY VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710104	ALLEGHENY	SPRINGDALE TWP	ALLEGHENY VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710201	ALLEGHENY	BEN AVON BORO	AVONWORTH S D	0	0.5	0.5	0	0	5	5	0	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710202	ALLEGHENY	BEN AVON HEIGHTS BORO	AVONWORTH S D	0	0.5	0.5	0	0	0	10	0	0	2		2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710203	ALLEGHENY	EMSWORTH BORO	AVONWORTH S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710204	ALLEGHENY	KILBUCK TWP	AVONWORTH S D	0	0.5	0.5	0	0	5	5	0	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710205	ALLEGHENY	OHIO TWP	AVONWORTH S D	0	0.5	0.5	0	0	47	5	12000	0	2	223	224	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710301	ALLEGHENY	EAST DEER TWP	DEER LAKES S D	1	0.5	0.5	0	0	47	5	12000	12000	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710302	ALLEGHENY	FRAZER TWP	DEER LAKES S D	1	0.5	0.5	0	0	47	5	12000	12000	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710303	ALLEGHENY	WEST DEER TWP	DEER LAKES S D	0	0.5	0.5	0	0	47	5	12000	12000	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710401	ALLEGHENY	ASPINWALL BORO	FOX CHAPEL AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710402	ALLEGHENY	BLAWNOX BORO	FOX CHAPEL AREA S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710403	ALLEGHENY	FOX CHAPEL BORO	FOX CHAPEL AREA S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710404	ALLEGHENY	INDIANA TWP	FOX CHAPEL AREA S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710405	ALLEGHENY	OHARA TWP	FOX CHAPEL AREA S D	0	0.8	0.5	0	0	47	5	12000	0	2	24	24	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710406	ALLEGHENY	SHARPSBURG BORO	FOX CHAPEL AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710501	ALLEGHENY	HAMPTON TWP	HAMPTON TOWNSHIP S D	0.5	0.5	0.5	0	0	52	0	12000	0	2	2		ALLEGHENY NORTH TAX COLLECTION DISTRICT
710601	ALLEGHENY	BRACKENRIDGE BORO	HIGHLANDS S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	35	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710602	ALLEGHENY	FAWN TWP	HIGHLANDS S D	1	0.5	0.5	0	0	15	5	12000	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710603	ALLEGHENY	HARRISON TWP	HIGHLANDS S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710604	ALLEGHENY	TARENTUM BORO	HIGHLANDS S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710701	ALLEGHENY	BRADFORD WOODS BORO	NORTH ALLEGHENY S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		ALLEGHENY NORTH TAX COLLECTION DISTRICT
710702	ALLEGHENY	FRANKLIN PARK BORO	NORTH ALLEGHENY S D	0.5	0.5	0.5	0	0	52	0	12000	0	2	2		ALLEGHENY NORTH TAX COLLECTION DISTRICT
710703	ALLEGHENY	MARSHALL TWP	NORTH ALLEGHENY S D	0.5	0.5	0.5	0	0	52	0	12000	0	2	2		ALLEGHENY NORTH TAX COLLECTION DISTRICT
710704	ALLEGHENY	MCCANDLESS TWP	NORTH ALLEGHENY S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		ALLEGHENY NORTH TAX COLLECTION DISTRICT
710801	ALLEGHENY	ROSS TWP	NORTH HILLS S D	0	0.5	0.5	0	0	47	5	12000	12000	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710802	ALLEGHENY	WEST VIEW BORO	NORTH HILLS S D	0	0.5	0.5	0	0	47	5	12000	12000	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710901	ALLEGHENY	AVALON BORO	NORTHGATE S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
710902	ALLEGHENY	BELLEVUE BORO	NORTHGATE S D	0	1	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
711001	ALLEGHENY	PINE TWP	PINE-RICHLAND S D	0.5	0.5	0.5	0	0	52	0	12000	0	2	2		ALLEGHENY NORTH TAX COLLECTION DISTRICT
711002	ALLEGHENY	RICHLAND TWP	PINE-RICHLAND S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		ALLEGHENY NORTH TAX COLLECTION DISTRICT
711101	ALLEGHENY	ALEPPO TWP	QUAKER VALLEY S D	0	0.5	0.5	0	0	39	0	12000	0	2	0		ALLEGHENY NORTH TAX COLLECTION DISTRICT
711102	ALLEGHENY	BELL ACRES BORO	QUAKER VALLEY S D	0.5	0.5	0.5	0	0	0	0	0	0	2			ALLEGHENY NORTH TAX COLLECTION DISTRICT
711103	ALLEGHENY	EDGEWORTH BORO	QUAKER VALLEY S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		ALLEGHENY NORTH TAX COLLECTION DISTRICT
711104	ALLEGHENY	GLENFIELD BORO	QUAKER VALLEY S D	1	0.5	0.5	0	0	10	0	0	0	2	127		ALLEGHENY NORTH TAX COLLECTION DISTRICT
711105	ALLEGHENY	HAYSVILLE BORO	QUAKER VALLEY S D	1	0.5	0.5	0	0	10	0	0	0	2	0		ALLEGHENY NORTH TAX COLLECTION DISTRICT
711106	ALLEGHENY	LEET TWP	QUAKER VALLEY S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		ALLEGHENY NORTH TAX COLLECTION DISTRICT
711107	ALLEGHENY	LEETSDALE BORO	QUAKER VALLEY S D	1	0.5	0.5	0	0	52	0	12000	0	2	156		ALLEGHENY NORTH TAX COLLECTION DISTRICT
711108	ALLEGHENY	GLEN OSBORNE BORO	QUAKER VALLEY S D	0.5	0.5	0.5	0	0	52	0	12000	0	2	0		ALLEGHENY NORTH TAX COLLECTION DISTRICT
711109	ALLEGHENY	SEWICKLEY BORO	QUAKER VALLEY S D	0	0.5	0.5	0	0	52	0	12000	0	2	0		ALLEGHENY NORTH TAX COLLECTION DISTRICT
711110	ALLEGHENY	SEWICKLEY HEIGHTS BORO	QUAKER VALLEY S D	0	0.5	0.5	0	0	0	0	0	0	2			ALLEGHENY NORTH TAX COLLECTION DISTRICT
711111	ALLEGHENY	SEWICKLEY HILLS BORO	QUAKER VALLEY S D	0	0.5	0.5	0	0	0	0	0	0	2			ALLEGHENY NORTH TAX COLLECTION DISTRICT
711201	ALLEGHENY	ETNA BORO	SHALER AREA S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
711202	ALLEGHENY	MILLVALE BORO	SHALER AREA S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
711203	ALLEGHENY	RESERVE TWP	SHALER AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
711204	ALLEGHENY	SHALER TWP	SHALER AREA S D	0.5	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY NORTH TAX COLLECTION DISTRICT
720101	ALLEGHENY	EAST MCKEESPORT BORO	EAST ALLEGHENY S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720102	ALLEGHENY	NORTH VERSAILLES TWP	EAST ALLEGHENY S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720103	ALLEGHENY	WALL BORO	EAST ALLEGHENY S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720104	ALLEGHENY	WILMERDING BORO	EAST ALLEGHENY S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720201	ALLEGHENY	ELIZABETH BORO	ELIZABETH FORWARD S D	0.5	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720202	ALLEGHENY	ELIZABETH TWP	ELIZABETH FORWARD S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720203	ALLEGHENY	FORWARD TWP	ELIZABETH FORWARD S D	0	0.5	0.5	0	0	5	5	0	0	2	2	2	ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720301	ALLEGHENY	MONROEVILLE BORO	GATEWAY S D	1	1	0.5	0	0	47	5	12000	12000	2	194	195	ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720302	ALLEGHENY	PITCAIRN BORO	GATEWAY S D	1	0.5	0.5	0	0	47	5	12000	12000	2	241	195	ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720401	ALLEGHENY	DRAVOSBURG BORO	MCKEESPORT AREA S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720402	ALLEGHENY	MCKEESPORT CITY	MCKEESPORT AREA S D	1	1.2	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720403	ALLEGHENY	SOUTH VERSAILLES TWP	MCKEESPORT AREA S D	0.5	0.5	0.5	0	0	0	5	0	0	2		2	ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720404	ALLEGHENY	VERSAILLES BORO	MCKEESPORT AREA S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720405	ALLEGHENY	WHITE OAK BORO	MCKEESPORT AREA S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720501	ALLEGHENY	PENN HILLS TWP	PENN HILLS S D	1	1.25	0.5	2000	2000	47	5	12000	0	2	2	2	ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720601	ALLEGHENY	PLUM BORO	PLUM BOROUGH S D	0	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720701	ALLEGHENY	OAKMONT BORO	RIVERVIEW S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720702	ALLEGHENY	VERONA BORO	RIVERVIEW S D	1	0.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720801	ALLEGHENY	GLASSPORT BORO	SOUTH ALLEGHENY S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720802	ALLEGHENY	LIBERTY BORO	SOUTH ALLEGHENY S D	0.5	0.5	0.5	0	0	52	0	12000	0	2	160		ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720803	ALLEGHENY	LINCOLN BORO	SOUTH ALLEGHENY S D	1	0.5	0.5	0	0	52	0	12000	0	2	162		ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720804	ALLEGHENY	PORT VUE BORO	SOUTH ALLEGHENY S D	1	0.5	0.5	0	0	0	0	0	0	2			ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
720901	ALLEGHENY	WILKINSBURG BORO	WILKINSBURG BOROUGH S D	1	1.5	0.5	0	0	47	5	12000	0	2	2	2	ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
721001	ALLEGHENY	BRADDOCK BORO	WOODLAND HILLS S D	1	1.5	0.5	0	0	52	0	12000	0	2	2		ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
721002	ALLEGHENY	BRADDOCK HILLS BORO	WOODLAND HILLS S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
721003	ALLEGHENY	CHALFANT BORO	WOODLAND HILLS S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
721004	ALLEGHENY	CHURCHILL BORO	WOODLAND HILLS S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
721005	ALLEGHENY	EAST PITTSBURGH BORO	WOODLAND HILLS S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
721006	ALLEGHENY	EDGEWOOD BORO	WOODLAND HILLS S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
721007	ALLEGHENY	FOREST HILLS BORO	WOODLAND HILLS S D	1	0.5	0.5	0	0	52	0	12000	0	2	111		ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
721008	ALLEGHENY	NORTH BRADDOCK BORO	WOODLAND HILLS S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
721009	ALLEGHENY	RANKIN BORO	WOODLAND HILLS S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
721010	ALLEGHENY	SWISSVALE BORO	WOODLAND HILLS S D	0	0.5	0.5	0	0	52	0	12000	0	2	2		ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
721011	ALLEGHENY	TURTLE CREEK BORO	WOODLAND HILLS S D	0	0.5	0.5	0	0	52	0	12000	0	2	297		ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
721012	ALLEGHENY	WILKINS TWP	WOODLAND HILLS S D	1	0.5	0.5	0	0	52	0	12000	0	2	2		ALLEGHENY SOUTHEAST TAX COLLECTION DISTRICT
730101	ALLEGHENY	BALDWIN BORO	BALDWIN-WHITEHALL S D	1	0.5	0.5	0	0	47	5	12000	0	24	0	24	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730102	ALLEGHENY	BALDWIN TWP	BALDWIN-WHITEHALL S D	0	0.5	0.5	0	0	47	5	12000	0	24	24	0	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730103	ALLEGHENY	PLEASANT HILLS BORO	BALDWIN-WHITEHALL S D	0	0.5	0.5	0	0	47	5	12000	0	24	0	0	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730104	ALLEGHENY	WHITEHALL BORO	BALDWIN-WHITEHALL S D	0	1.2	0.5	0	0	47	5	12000	0	24	24	0	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730105	ALLEGHENY	PITTSBURGH CITY	BALDWIN-WHITEHALL S D	1	1	0.5	0	0	47	5	12000	0	24	242	242	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730201	ALLEGHENY	BETHEL PARK BORO	BETHEL PARK S D	0	1.25	0.5	0	0	52	0	12000	0	24	2		ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730202	ALLEGHENY	CASTLE SHANNON BORO	BETHEL PARK S D	1	0.5	0.5	0	0	47	0	12000	0	24	24		ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730301	ALLEGHENY	BRENTWOOD BORO	BRENTWOOD BORO S D	0	0.5	0.5	0	0	47	5	12000	0	24	24	24	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730401	ALLEGHENY	CARNEGIE BORO	CARLYNTON S D	1	0.5	0.5	0	0	52	0	12000	0	24	24		ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730402	ALLEGHENY	CRAFTON BORO	CARLYNTON S D	1	0.5	0.5	0	0	52	0	12000	0	24	24		ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730403	ALLEGHENY	ROSSLYN FARMS BORO	CARLYNTON S D	0	0.5	0.5	0	0	52	0	12000	0	24	24		ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730501	ALLEGHENY	BRIDGEVILLE BORO	CHARTIERS VALLEY S D	0	0.5	0.5	0	0	47	5	12000	0	24	24	24	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730502	ALLEGHENY	COLLIER TWP	CHARTIERS VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	24	24	24	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730503	ALLEGHENY	HEIDELBERG BORO	CHARTIERS VALLEY S D	0.5	0.5	0.5	0	0	47	5	12000	0	24	24	24	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730504	ALLEGHENY	SCOTT TWP	CHARTIERS VALLEY S D	0	0.5	0.5	0	0	47	5	12000	0	24	24	24	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730601	ALLEGHENY	CLAIRTON CITY	CLAIRTON CITY S D	0	1	0.5	0	0	47	5	12000	0	24	2	2	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730701	ALLEGHENY	CORAOPOLIS BORO	CORNELL S D	0	0.5	0.5	0	0	47	5	12000	12000	24	24	24	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730702	ALLEGHENY	NEVILLE TWP	CORNELL S D	0	0.5	0.5	0	0	47	5	12000	12000	24	24	24	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730801	ALLEGHENY	DUQUESNE CITY	DUQUESNE CITY S D	1	0.5	0.5	0	0	47	5	12000	0	24	2	2	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730901	ALLEGHENY	CASTLE SHANNON BORO	KEYSTONE OAKS S D	1	0.5	0.5	0	0	47	5	12000	0	24	24	24	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730902	ALLEGHENY	DORMONT BORO	KEYSTONE OAKS S D	1	0.5	0.5	0	0	47	5	12000	0	24	24	24	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
730903	ALLEGHENY	GREEN TREE BORO	KEYSTONE OAKS S D	1	0.6	0.5	0	0	47	5	12000	0	24	24	24	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731001	ALLEGHENY	INGRAM BORO	MONTOUR S D	1	0.5	0.5	0	0	10	0	0	0	24	24		ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731002	ALLEGHENY	KENNEDY TWP	MONTOUR S D	1	0.5	0.5	0	0	52	0	12000	0	24	24		ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731003	ALLEGHENY	PENNSBURY VILLAGE BORO	MONTOUR S D	1	0.5	0.5	0	0	0	0	0	0	24			ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731004	ALLEGHENY	ROBINSON TWP	MONTOUR S D	1	0.5	0.5	0	0	52	0	12000	0	24	24		ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731005	ALLEGHENY	THORNBURG BORO	MONTOUR S D	0	0.5	0.5	0	0	52	0	12000	0	24	24		ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731101	ALLEGHENY	CRESCENT TWP	MOON AREA S D	0	0.5	0.5	0	0	47	5	12000	1000	24	2	24	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731102	ALLEGHENY	MOON TWP	MOON AREA S D	1	0.5	0.5	0	0	47	5	12000	1000	24	24	24	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731201	ALLEGHENY	MT LEBANON TWP	MOUNT LEBANON S D	0	1	0.5	0	0	47	5	12000	12000	24	24	24	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731301	ALLEGHENY	SOUTH FAYETTE TWP	SOUTH FAYETTE TWP S D	1	0.5	0.5	0	0	47	5	12000	0	24	24	24	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731401	ALLEGHENY	SOUTH PARK TWP	SOUTH PARK S D	1	0.5	0.5	0	0	47	5	12000	0	24	279	279	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731501	ALLEGHENY	HOMESTEAD BORO	STEEL VALLEY S D	1	0.5	0.5	0	0	47	5	12000	0	24	2	2	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731502	ALLEGHENY	MUNHALL BORO	STEEL VALLEY S D	0	0.5	0.5	0	0	47	5	12000	0	24	206	207	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731503	ALLEGHENY	WEST HOMESTEAD BORO	STEEL VALLEY S D	0	0.5	0.5	0	0	47	5	12000	0	24	2	2	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731601	ALLEGHENY	MCKEES ROCKS BORO	STO-ROX S D	0	0.5	0.5	0	0	47	5	12000	0	24	24	24	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731602	ALLEGHENY	STOWE TWP	STO-ROX S D	1	0.5	0.5	0	0	47	5	12000	0	24	24	24	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731701	ALLEGHENY	UPPER ST CLAIR TWP	UPPER ST CLAIR TWP S D	0.5	0.8	0.5	3200	0	52	0	12000	0	24	24		ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731801	ALLEGHENY	FINDLAY TWP	WEST ALLEGHENY S D	1	0.5	0.5	0	0	47	5	12000	0	24	0	0	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731802	ALLEGHENY	NORTH FAYETTE TWP	WEST ALLEGHENY S D	1	0.5	0.5	0	0	47	5	12000	0	24	218	219	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731803	ALLEGHENY	OAKDALE BORO	WEST ALLEGHENY S D	0	0.5	0.5	0	0	47	5	12000	0	24	24	24	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731901	ALLEGHENY	JEFFERSON HILLS BORO	WEST JEFFERSON HILLS S D	1	0.5	0.5	0	0	47	5	12000	0	24	24	24	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731902	ALLEGHENY	PLEASANT HILLS BORO	WEST JEFFERSON HILLS S D	0	0.5	0.5	0	0	47	5	12000	0	24	0	0	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
731903	ALLEGHENY	WEST ELIZABETH BORO	WEST JEFFERSON HILLS S D	0	0.5	0.5	0	0	20	5	12000	0	24	24	24	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
732001	ALLEGHENY	WEST MIFFLIN BORO	WEST MIFFLIN AREA S D	1	0.5	0.5	0	0	47	5	12000	12000	24	330	330	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
732002	ALLEGHENY	WHITAKER BORO	WEST MIFFLIN AREA S D	0	0.5	0.5	0	0	5	5	0	12000	24	24	330	ALLEGHENY SOUTHWEST TAX COLLECTION DISTRICT
"""
