# Root Cause Analysis: Dependency Graph & Upload Folder Issues

## Issue 1: Project Level Dependency Graph Not Showing in UI

### Symptoms
- Dependency graph JSON section shows "Loading..." or error message
- No graph data displayed in the analytics dashboard

### Root Causes Identified

1. **Insufficient Error Handling**
   - Frontend was checking `graphData.nodes || graphData.edges` which returns true even for empty arrays
   - No detailed error messages to help diagnose API issues
   - No logging to track API calls and responses

2. **API Response Validation**
   - Frontend didn't properly validate if the response contains actual data
   - Empty arrays were treated as valid data
   - No check for API errors or network failures

3. **Backend Endpoint Path Resolution**
   - Backend looks for `project_dependency_graph.json` in:
     - `project_dir/analysis/project_dependency_graph.json`
     - `project_dir/analysis/analysis/project_dependency_graph.json`
   - If file doesn't exist, returns empty structure but frontend doesn't indicate this clearly

### Fixes Applied

1. **Enhanced Error Handling** (`app.js`)
   - Added proper validation: `Array.isArray(graphData.nodes) && graphData.nodes.length > 0`
   - Added console logging for debugging
   - Improved error messages with actionable guidance
   - Added checks for API response structure

2. **Better User Feedback**
   - Clear messages when graph is empty vs. missing
   - Instructions on what to check if graph fails to load
   - Console logging for developers to debug issues

### Testing Recommendations

1. **Verify API Endpoint**
   ```bash
   curl http://localhost:8000/api/v1/{project_id}/wiki/architecture
   ```

2. **Check File Existence**
   - Verify `project_dependency_graph.json` exists in analysis directory
   - Check file permissions and format

3. **Browser Console**
   - Check for error messages
   - Verify API calls are being made
   - Check response structure

---

## Issue 2: Upload Folder Appearing in Other Screens

### Symptoms
- Folder upload page (`folder-page`) visible when navigating to other pages
- Page visibility not properly managed

### Root Causes Identified

1. **CSS Class Management**
   - Pages rely on `.active` class for visibility
   - CSS uses `display: none` for `.page` and `display: block` for `.page.active`
   - Potential race condition or timing issue with class removal

2. **Navigation Flow**
   - Multiple entry points to folder page:
     - From Code Conversion page
     - From Code Wiki Setup page
   - Back button navigation might not properly hide previous page

3. **Page Initialization**
   - All pages exist in DOM simultaneously
   - Only CSS classes control visibility
   - No explicit cleanup when navigating away

### Fixes Applied

1. **Improved showPage Function** (`app.js`)
   - Ensured all pages have `active` class removed before showing new page
   - Added console logging for page navigation debugging
   - Explicit class management

2. **CSS Verification**
   - Confirmed CSS rules are correct:
     ```css
     .page { display: none; }
     .page.active { display: block; }
     ```

### Testing Recommendations

1. **Navigation Testing**
   - Navigate: Home → Products → Code Wiki → Folder Upload → Back
   - Verify folder page is hidden when navigating away
   - Check browser console for navigation logs

2. **Multiple Page Navigation**
   - Quickly switch between pages
   - Verify only one page is visible at a time
   - Check for any visual glitches

3. **Browser DevTools**
   - Inspect page elements
   - Verify `.active` class is only on current page
   - Check computed styles for `display` property

---

## Additional Improvements Made

1. **Better Logging**
   - Added console.log statements for dependency graph loading
   - Added page navigation logging
   - Error messages include more context

2. **User Experience**
   - Clearer error messages
   - Better feedback when data is missing
   - Actionable guidance in error messages

---

## Next Steps for Further Investigation

If issues persist:

1. **Dependency Graph**
   - Check backend logs for API errors
   - Verify analysis has completed successfully
   - Check file paths in backend configuration
   - Verify API response format matches frontend expectations

2. **Upload Folder Visibility**
   - Check for JavaScript errors preventing page navigation
   - Verify no other code is manipulating page visibility
   - Check for CSS conflicts
   - Test in different browsers

3. **General Debugging**
   - Enable verbose logging
   - Check network tab for API calls
   - Verify backend is running and accessible
   - Check browser console for errors

---

## Files Modified

1. `/Frontend2/app.js`
   - Enhanced `loadDashboardData()` function with better error handling
   - Improved `showPage()` function with logging
   - Added validation for dependency graph data

2. `/Frontend2/RCA_DEPENDENCY_GRAPH_AND_UPLOAD_ISSUES.md` (this file)
   - Documentation of issues and fixes

---

## Verification Checklist

- [ ] Dependency graph loads and displays JSON correctly
- [ ] Error messages are clear and helpful
- [ ] Upload folder page only appears when navigating to it
- [ ] Other pages properly hide when navigating away
- [ ] Console logs show proper navigation flow
- [ ] No JavaScript errors in browser console
- [ ] API endpoints return expected data structure
